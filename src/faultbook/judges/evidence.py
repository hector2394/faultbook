import hashlib
import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Literal

from pydantic import ValidationError

from faultbook.api.trace import resolved_trace
from faultbook.ingest import policy
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.jsonl.mapping import ADAPTER, load_mapping
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.messages import tool_reply
from faultbook.ingest.otlp.attempts import outcome, retry_summary
from faultbook.ingest.otlp.genai import (
    TRANSFER,
    agent_quotes,
    message_parts,
    message_text,
    reply_text,
    requested_calls,
)
from faultbook.ingest.otlp.summary import SpanEvidence, covers_tool_calls, recorded_tools
from faultbook.ingest.otlp.values import ARGUMENTS, INPUT, RESULT, Fields
from faultbook.ingest.project import Item, read_development_item
from faultbook.ingest.records import Json
from faultbook.judges.checks import (
    Evidence,
    Measurements,
    Payload,
    Reply,
    Result,
    Snapshot,
    ToolErrorRange,
    ToolResult,
)
from faultbook.judges.ending import explain_doubt
from faultbook.judges.models import SourceField
from faultbook.judges.observations import eligible_items
from faultbook.review.session import ReviewError

_TOO_LARGE = Result(status="Missing evidence", reason="Evidence exceeds the review limit.")


@dataclass(frozen=True)
class Trace:
    item: int
    key: str
    revision: int
    group: int


def development(db: sqlite3.Connection) -> dict[str, Trace]:
    rows = db.execute("""
        SELECT i.id,k.key,q.revision,g.policy_id FROM items i
        JOIN ui_item_keys k ON k.item_id=i.id JOIN review_queue q ON q.item_id=i.id
        JOIN input_groups g ON g.id=i.group_id
        WHERE g.split='development' AND NOT g.retired ORDER BY q.position
    """)
    return {row[1]: Trace(*row) for row in rows}


def eligible_traces(
    db: sqlite3.Connection, traces: dict[str, Trace], verified: set[bytes] | None = None
) -> list[Trace]:
    eligible = eligible_items(db, verified)
    return [t for t in traces.values() if t.item in eligible]


def batch_digest(eligible: list[Trace]) -> str:
    return hashlib.sha256(repr(eligible).encode()).hexdigest()


def _source_field(source: str, raw: str, field: Literal["input", "answer"]) -> SourceField | None:
    try:
        mapping = load_mapping(json.loads(raw))
        path = mapping.paths["response" if field == "answer" else "input"]
        replace(mapping, judge=(path,)).validate_sharing()
    except Problem:
        return None
    token = hashlib.sha256(json.dumps([source, raw, field]).encode()).hexdigest()
    return SourceField(source=source, field=field, path=path, token=token)


def list_fields(rows: Iterable[tuple[str, str]]) -> list[SourceField]:
    return [
        entry
        for source, raw in rows
        for field in ("input", "answer")
        if (entry := _source_field(source, raw, field))
    ]


def source_fields(db: sqlite3.Connection) -> list[SourceField]:
    rows = db.execute(
        """
        SELECT DISTINCT b.source,b.mapping FROM batches b
        WHERE b.adapter=? AND EXISTS (
            SELECT 1 FROM fragments f JOIN reviewed_items i ON i.id=f.item_id
            JOIN review_queue q ON q.item_id=i.id
            WHERE f.batch_id=b.id AND i.split='development' AND NOT i.retired
            AND NOT i.needs_confirmation AND NOT i.conflicting
        ) ORDER BY b.source,b.mapping
    """,
        (ADAPTER,),
    )
    return list_fields(rows)


def _text(
    db: sqlite3.Connection,
    item: Item,
    calls: list[SpanEvidence],
    field: Literal["input", "answer"],
    approvals: list[str],
) -> str | None:
    name = "outcome" if field == "answer" else "input"
    facts = [fact for fact, _ in item.resolutions if fact.field == (name,)]
    if not facts:
        facts = [fact for fact in item.facts if fact.field == (name,)]
    if not facts and field == "answer":
        return _printable(_final_text(calls))
    if len(facts) != 1:
        return None
    fact = facts[0]
    mapped = False
    for batch in fact.batches:
        adapter, source, raw = db.execute(
            "SELECT adapter,source,mapping FROM batches WHERE id=?", (batch,)
        ).fetchone()
        if adapter == ADAPTER:
            mapped = True
            entry = _source_field(source, raw, field)
            if not entry:
                return None
            if entry.token not in approvals:
                raise ReviewError("Approve the current JSONL mapping before judging.")
    value = fact.value
    if name == "outcome":
        if (
            not isinstance(value, dict)
            or value.get("state") != "response"
            or value.get("truncated")
        ):
            return None
        value = value.get("value")
    if name == "input" and isinstance(value, list) and not mapped:
        first = calls and calls[0].fields.get(INPUT) == value
        value = message_text(value, "user") if first else None
    # Never stringify mapped containers: later keys can include labels or references.
    return _printable(value)


def _final_text(calls: list[SpanEvidence]) -> str | None:
    """Return what the last model call wrote. A run that ends in a tool call has no answer."""
    if not calls or calls[-1].status == "error":
        return None
    return reply_text(calls[-1].fields)


def model_turn(spans: list[SpanEvidence], *, handoffs: bool) -> list[SpanEvidence]:
    """Return the model calls of a run, or none if a side call could pass for the agent."""
    calls = [span for span in spans if span.operation == "model"]
    if any(call.start_ns is None for call in calls):
        return []
    for earlier, later in pairwise(calls):
        if not _continues(earlier, later) and not (handoffs and _takes_over(earlier, later)):
            return []
    return calls


def _takes_over(earlier: SpanEvidence, later: SpanEvidence) -> bool:
    """Whether the next call is the agent that ADK transferred the same question to."""
    before, after = earlier.fields.get(INPUT), later.fields.get(INPUT)
    if not isinstance(before, list) or not isinstance(after, list):
        return False
    asked = [name for _, name in requested_calls(earlier.fields) or ()]
    return (
        TRANSFER in asked
        and any(map(agent_quotes, after))
        and _questions(before) == _questions(after)
    )


def _questions(messages: list[Json]) -> list[Json]:
    return [
        message
        for message in messages
        if isinstance(message, dict)
        and message.get("role") == "user"
        and not agent_quotes(message)
        and not all(map(tool_reply, message_parts(message)))
    ]


def _continues(earlier: SpanEvidence, later: SpanEvidence) -> bool:
    before, after = earlier.fields.get(INPUT), later.fields.get(INPUT)
    if not isinstance(before, list) or not isinstance(after, list):
        return False
    if after[: len(before)] != before:
        return False
    added = after[len(before) :]
    if not added:
        # Only a retry repeats the same messages.
        return earlier.status == "error"
    # A new user message starts another task, such as a summary of the conversation.
    return all(
        all(map(tool_reply, message_parts(message)))
        and not (message.get("parts") and message.get("content"))
        for message in added
        if isinstance(message, dict) and message.get("role") == "user"
    )


def _printable(value: Json) -> str | None:
    return _escape(value) if isinstance(value, str) else None


def _escape(text: str) -> str:
    """Spell out unpaired surrogates, which no response or request can carry."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


def _clean(value: Json) -> Json:
    if isinstance(value, str):
        return _escape(value)
    if isinstance(value, list):
        return [_clean(entry) for entry in value]
    if isinstance(value, dict):
        return {_escape(key): _clean(entry) for key, entry in value.items()}
    return value


def prepare(db: sqlite3.Connection, trace: Trace, snapshot: Snapshot) -> Payload | Result:
    """Read what the judge will see, and record that the trace was used."""
    evidence = _read_evidence(db, trace)
    if evidence is None:
        return _TOO_LARGE
    item, spans, unlinked = evidence
    policy.expose(db, item.group_id, item.id, item.revision, context_incomplete=True)
    return build_payload(db, item, spans, snapshot, unlinked=unlinked)


def read_payload(db: sqlite3.Connection, trace: Trace, snapshot: Snapshot) -> Payload | Result:
    evidence = _read_evidence(db, trace)
    if evidence is None:
        return _TOO_LARGE
    item, spans, unlinked = evidence
    return build_payload(db, item, spans, snapshot, unlinked=unlinked)


def _read_evidence(
    db: sqlite3.Connection, trace: Trace
) -> tuple[Item, list[tuple[SpanEvidence, Fields]], bool] | None:
    try:
        item = read_development_item(db, trace.item, bounded=True)
    except DetailUnavailable:
        return None
    if not item or item.retired:
        raise ReviewError("Trace unavailable.")
    summary, spans, conflict = resolved_trace(item)
    if item.ambiguous or item.conflicting or conflict is not False:
        raise ReviewError("Resolve evidence and input conflicts before judging.")
    return item, spans, bool(summary and summary.unlinked_logs)


def _tool_results(
    spans: list[SpanEvidence], snapshot: Snapshot, unlinked: bool
) -> list[ToolResult] | None:
    tools = recorded_tools(spans, ordered=False, placeholders=snapshot.check_version > 2)
    if tools is None or (
        isinstance(snapshot.settings.rule, Measurements)
        and (unlinked or not covers_tool_calls(spans, tools))
    ):
        return None
    return [
        ToolResult(
            tool=_printable(span.fields.get("gen_ai.tool.name")),
            arguments=_clean(span.fields.get(ARGUMENTS)),
            result=_clean(span.fields.get(RESULT)),
            failed="failed" in span.tool_flags,
        )
        for span in tools
    ]


def _has_outcome(item: Item) -> bool:
    return any(fact.field == ("outcome",) for fact in item.facts)


def _tool_payload(
    steps: list[SpanEvidence], snapshot: Snapshot, unlinked: bool
) -> Payload | Result:
    tools = [span for span in steps if span.operation == "tool"]
    unknown = [tool for tool in tools if outcome(tool) == "unknown"]
    exact_only = snapshot.check_version < 4
    if not tools or (exact_only and unknown) or any("truncated" in t.tool_flags for t in unknown):
        return Result(status="Missing evidence", reason="Complete tool spans required.")
    errors = sum("failed" in tool.tool_flags for tool in tools)
    evidence: Evidence = {"tool_errors": errors}
    rule = snapshot.settings.rule
    if exact_only:
        return Payload(rule=rule, evidence=evidence)
    complete = not unlinked and covers_tool_calls(steps, tools)
    if unknown or not complete:
        evidence["tool_errors"] = ToolErrorRange(
            minimum=errors, maximum=errors + len(unknown) if complete else None
        )
    return Payload(rule=rule, evidence=evidence, retry=retry_summary(steps))


def build_payload(
    db: sqlite3.Connection,
    item: Item,
    spans: list[tuple[SpanEvidence, Fields]],
    snapshot: Snapshot,
    *,
    unlinked: bool = False,
) -> Payload | Result:
    # Judges frozen in 1.1.0 have version 2 and must keep reading the same evidence.
    reads_adk = snapshot.check_version > 2
    steps = [span for span, _ in spans]
    calls = model_turn(steps, handoffs=reads_adk)
    evidence: Evidence = {}
    for field in snapshot.settings.fields:
        if field == "tool_errors":
            return _tool_payload(steps, snapshot, unlinked)
        if field == "tool_results":
            try:
                results = _tool_results(steps, snapshot, unlinked)
            except (ValidationError, RecursionError):
                # A result nested too deeply must not stop the runs that follow it.
                return _TOO_LARGE
            if results is None:
                return Result(status="Missing evidence", reason="Complete tool results required.")
            evidence[field] = results
        else:
            text = _text(db, item, calls, field, snapshot.approvals)
            unanswered = not (text and text.strip()) and not _has_outcome(item)
            if unanswered and isinstance(snapshot.settings.rule, Reply):
                if doubt := explain_doubt(steps, calls):
                    return Result(status="Missing evidence", reason=doubt)
                text = ""
            if text is None:
                return Result(status="Missing evidence", reason=f"Missing plain text for {field}.")
            evidence[field] = text
    return Payload(rule=snapshot.settings.rule, evidence=evidence)
