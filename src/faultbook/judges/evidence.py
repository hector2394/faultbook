import hashlib
import json
import sqlite3
from dataclasses import dataclass, replace
from typing import Literal

from faultbook.api.trace import resolved_trace
from faultbook.ingest import policy
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.jsonl.mapping import ADAPTER, load_mapping
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.otlp.values import RESULT
from faultbook.ingest.project import Item, read_development_item
from faultbook.judges.checks import Evidence, Payload, Result, Snapshot
from faultbook.judges.models import SourceField
from faultbook.review.session import ReviewError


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


def eligible_traces(db: sqlite3.Connection, traces: dict[str, Trace]) -> list[Trace]:
    rows = db.execute(
        """
        SELECT i.id, EXISTS (
            SELECT 1 FROM fragments f JOIN batches b ON b.id=f.batch_id
            WHERE f.item_id=i.id AND b.adapter != ?
        ) FROM reviewed_items i WHERE i.split='development' AND NOT i.retired
        AND NOT i.needs_confirmation AND NOT i.conflicting
    """,
        (ADAPTER,),
    )
    eligible = {key for key, has_spans in rows if not has_spans or _resolved(db, key)}
    return [t for t in traces.values() if t.item in eligible]


def _resolved(db: sqlite3.Connection, key: int) -> bool:
    try:
        item = read_development_item(db, key, bounded=True)
    except DetailUnavailable:
        # The runner records oversized evidence as missing without calling the check.
        return True
    return item is not None and resolved_trace(item)[2] is False


def _source_field(source: str, raw: str, field: Literal["input", "answer"]) -> SourceField | None:
    try:
        mapping = load_mapping(json.loads(raw))
        path = mapping.paths["response" if field == "answer" else "input"]
        replace(mapping, judge=(path,)).validate_sharing()
    except Problem:
        return None
    token = hashlib.sha256(json.dumps([source, raw, field]).encode()).hexdigest()
    return SourceField(source=source, field=field, path=path, token=token)


def source_fields(db: sqlite3.Connection) -> list[SourceField]:
    rows = db.execute(
        """
        SELECT DISTINCT b.source,b.mapping FROM batches b
        JOIN fragments f ON f.batch_id=b.id JOIN reviewed_items i ON i.id=f.item_id
        JOIN review_queue q ON q.item_id=i.id
        WHERE b.adapter=? AND i.split='development' AND NOT i.retired
        AND NOT i.needs_confirmation AND NOT i.conflicting ORDER BY b.source,b.mapping
    """,
        (ADAPTER,),
    )
    return [
        entry
        for source, raw in rows
        for field in ("input", "answer")
        if (entry := _source_field(source, raw, field))
    ]


def _text(
    db: sqlite3.Connection, item: Item, field: Literal["input", "answer"], approvals: list[str]
) -> str | None:
    name = "outcome" if field == "answer" else "input"
    facts = [fact for fact, _ in item.resolutions if fact.field == (name,)]
    if not facts:
        facts = [fact for fact in item.facts if fact.field == (name,)]
    if len(facts) != 1:
        return None
    fact = facts[0]
    for batch in fact.batches:
        adapter, source, raw = db.execute(
            "SELECT adapter,source,mapping FROM batches WHERE id=?", (batch,)
        ).fetchone()
        if adapter == ADAPTER:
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
    # Never stringify mapped containers: later keys can include labels or references.
    if not isinstance(value, str):
        return None
    return value.encode("utf-8", "backslashreplace").decode("utf-8")


def prepare(db: sqlite3.Connection, trace: Trace, snapshot: Snapshot) -> Payload | Result:
    try:
        item = read_development_item(db, trace.item, bounded=True)
    except DetailUnavailable:
        return Result(status="Missing evidence", reason="Evidence exceeds the review limit.")
    if not item or item.retired:
        raise ReviewError("Trace unavailable.")
    _, spans, conflict = resolved_trace(item)
    if item.ambiguous or item.conflicting or conflict is not False:
        raise ReviewError("Resolve evidence and input conflicts before judging.")
    policy.expose(db, item.group_id, item.id, item.revision, context_incomplete=True)
    evidence: Evidence = {}
    for field in snapshot.settings.fields:
        if field == "tool_errors":
            tools = [s for s, _ in spans if s.operation == "tool"]
            if not tools or any(
                "failed" not in span.tool_flags
                and span.status != "ok"
                and (
                    RESULT not in span.fields
                    or "truncated" in span.tool_flags
                    or "empty" in span.tool_flags
                )
                for span in tools
            ):
                return Result(status="Missing evidence", reason="Complete tool spans required.")
            evidence[field] = sum("failed" in span.tool_flags for span in tools)
        else:
            text = _text(db, item, field, snapshot.approvals)
            if text is None:
                return Result(status="Missing evidence", reason=f"Missing plain text for {field}.")
            evidence[field] = text
    return Payload(rule=snapshot.settings.rule, evidence=evidence)
