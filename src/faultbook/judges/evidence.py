import json
import sqlite3
from dataclasses import dataclass, replace

from faultbook.api.trace import trace_of
from faultbook.ingest import policy
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.jsonl.mapping import ADAPTER, load_mapping
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.project import Item, read_development_item
from faultbook.judges.checks import Evidence, Payload, Result, Snapshot, render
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


def _text(db: sqlite3.Connection, item: Item, name: str) -> str | None:
    facts = [fact for fact, _ in item.resolutions if fact.field == (name,)]
    if not facts:
        facts = [fact for fact in item.facts if fact.field == (name,)]
    if len(facts) != 1:
        return None
    fact = facts[0]
    for batch in fact.batches:
        adapter, raw = db.execute(
            "SELECT adapter,mapping FROM batches WHERE id=?", (batch,)
        ).fetchone()
        if adapter == ADAPTER:
            try:
                mapping = load_mapping(json.loads(raw))
                path = mapping.paths["response" if name == "outcome" else "input"]
                replace(mapping, judge=(path,)).validate_sharing()
            except Problem:
                return None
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
    spans, conflict = trace_of(item)
    if item.ambiguous or item.conflicting or conflict is not False:
        raise ReviewError("Resolve evidence and input conflicts before judging.")
    policy.expose(db, item.group_id, item.id, item.revision, context_incomplete=True)
    evidence: Evidence = {}
    for field in snapshot.settings.fields:
        if field == "tool_errors":
            tools = [s for s in spans.spans if s.operation == "tool"] if spans else []
            if not spans or spans.truncated or not tools:
                return Result(status="Missing evidence", reason="Complete tool spans required.")
            evidence[field] = sum("failed" in span.tool_flags for span in tools)
        else:
            text = _text(db, item, "outcome" if field == "answer" else "input")
            if text is None:
                return Result(status="Missing evidence", reason=f"Missing plain text for {field}.")
            evidence[field] = text
    return render(snapshot, evidence)
