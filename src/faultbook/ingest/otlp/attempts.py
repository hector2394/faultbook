"""What recorded tool attempts establish, independently of the final answer."""

from typing import Literal

from faultbook.ingest.otlp.genai import identity
from faultbook.ingest.otlp.summary import SpanEvidence
from faultbook.ingest.otlp.values import ARGUMENTS, RESULT, canonical


def outcome(span: SpanEvidence) -> Literal["failed", "succeeded", "unknown"]:
    if "failed" in span.tool_flags:
        return "failed"
    if span.status == "ok" or (
        RESULT in span.fields and not span.tool_flags.intersection({"empty", "truncated"})
    ):
        return "succeeded"
    return "unknown"


def _request(span: SpanEvidence) -> tuple[str, str] | None:
    name = span.fields.get("gen_ai.tool.name")
    if not name and span.name and span.name.startswith("execute_tool "):
        name = span.name.removeprefix("execute_tool ")
    args = span.fields.get(ARGUMENTS)
    if not isinstance(name, str) or not name.strip() or not isinstance(args, dict):
        return None
    return name, canonical(args)


def retry_summary(spans: list[SpanEvidence]) -> str | None:
    tools = [s for s in spans if s.operation == "tool"]
    if not any("failed" in s.tool_flags for s in tools):
        return None
    previous_end = -1
    ids: set[str | int] = set()
    pending: set[tuple[str, str]] = set()
    matched = later_success = uncertain = failed = False
    for tool in tools:
        call_id = identity(tool.fields, "gen_ai.tool.call.id")
        if call_id is not None:
            if call_id in ids:
                return "Repeated call ID. Retry unclear. Judge the answer separately."
            ids.add(call_id)
        start, end = tool.start_ns, tool.end_ns
        if start is None or end is None or start < previous_end or end <= start:
            return "Retry order unclear. Judge the answer separately."
        previous_end = end
        state = outcome(tool)
        if state == "failed":
            failed = True
            if key := _request(tool):
                pending.add(key)
        elif failed and state == "succeeded":
            later_success = True
            if (key := _request(tool)) and key in pending:
                matched = True
                pending.remove(key)
        elif failed:
            uncertain = True
    if matched:
        note = "A matching retry succeeded."
    elif later_success:
        note = "A later call succeeded. Retry not confirmed."
    elif uncertain:
        note = "Retry outcome unclear."
    else:
        note = "No successful retry recorded."
    return note + " Judge the answer separately."
