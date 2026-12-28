import re

from faultbook.ingest.otlp.genai import requested_calls
from faultbook.ingest.otlp.summary import SpanEvidence, recorded_tools
from faultbook.ingest.otlp.values import INPUT, OUTPUT, RESULT
from faultbook.ingest.records import canonical

# A name or a message is only a hint, so a match withholds the verdict.
_HANDS_OVER = re.compile(
    r"transfer_?to|hand_?off|escalate|set_model_response"
    r"|(final|submit)_?(answer|response|result|output)"
    r"|(ask|respond|reply|message)_?(to_?)?(user|human|customer)",
    re.IGNORECASE,
)
_NEEDS_APPROVAL = re.compile(r"approv|confirm", re.IGNORECASE)
_NAME_LIMIT = 100


def explain_doubt(spans: list[SpanEvidence], calls: list[SpanEvidence]) -> str | None:
    """Say why a trace cannot prove that its run ended without a reply. None means it can."""
    if not _has_ended(spans):
        return "The trace does not show the whole run."
    if not calls:
        return "The model calls do not form one conversation."
    last = calls[-1]
    if _ended_in_error(spans, last):
        return "The run ended in an error."
    if any(span.operation == "span" and OUTPUT in span.fields for span in spans):
        return "The run records an output outside its model calls."
    if not last.silent or INPUT not in last.fields:
        return "The last model call has no clear ending."
    # A model may also stop silently after a tool that already answered the user.
    asking = [call for call in calls if requested_calls(call.fields)][-1:]
    asked = max(map(_start, asking), default=0)
    tools = [span for span in spans if span.operation == "tool" and _start(span) >= asked]
    if asking:
        recorded = recorded_tools(spans, ordered=False, placeholders=True)
        if recorded is None or len(tools) < len(requested_calls(asking[0].fields) or ()):
            return "Complete tool results required."
    steps = [last, *tools] if asking == [last] else [last]
    end = max(span.end_ns or 0 for span in steps)
    if any(_start(span) > end and span.operation != "wrapper" for span in spans):
        return "Something ran after the last model or tool call."
    return next(filter(None, map(_explain_tool, tools)), None)


def _start(span: SpanEvidence) -> int:
    return span.start_ns or 0


def _has_ended(spans: list[SpanEvidence]) -> bool:
    """An outermost span is only saved once the run is over, so a cut-off trace lacks it."""
    roots = [span for span in spans if span.parent_id is None]
    if len(roots) != 1 or roots[0].operation != "span":
        return False
    start, end = roots[0].start_ns, roots[0].end_ns
    if start is None or end is None:
        return False
    ids = {span.span_id for span in spans if span.span_id}
    return all(
        span.span_id
        and span.start_ns is not None
        and span.end_ns is not None
        and start <= span.start_ns <= span.end_ns <= end
        and (span.parent_id is None or span.parent_id in ids)
        for span in spans
    )


def _ended_in_error(spans: list[SpanEvidence], last: SpanEvidence) -> bool:
    enclosing = [
        span
        for span in spans
        if span.operation == "span"
        and _start(span) <= _start(last)
        and (span.end_ns or 0) >= (last.end_ns or 0)
    ]
    return any(
        span.status == "error" or span.fields.get("error.type") for span in (last, *enclosing)
    )


def _explain_tool(tool: SpanEvidence) -> str | None:
    name = str(tool.fields.get("gen_ai.tool.name") or tool.name)
    shown = name[:_NAME_LIMIT].encode("utf-8", "backslashreplace").decode("utf-8")
    if _HANDS_OVER.search(name):
        return f"The run ended with {shown}, which may hand over or deliver the answer."
    if "failed" in tool.tool_flags and _NEEDS_APPROVAL.search(canonical(tool.fields.get(RESULT))):
        return f"The run ended while {shown} may be waiting for approval."
    return None
