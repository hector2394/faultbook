import sqlite3
from dataclasses import dataclass, replace

from faultbook.api.evidence_history import version_fields
from faultbook.api.evidence_projection import safe_text
from faultbook.api.trace import resolved_trace
from faultbook.comparison.models import Attempt, BatchPair, SavedBatch
from faultbook.ingest import policy
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.item_search import OutcomeState
from faultbook.ingest.jsonl import ADAPTER
from faultbook.ingest.otlp.genai import reply_text
from faultbook.ingest.project import Item, read_development_item
from faultbook.ingest.records import fingerprint
from faultbook.judges.evidence import model_turn
from faultbook.review.models import Label
from faultbook.review.session import ReviewError, read_queue


@dataclass(frozen=True)
class Batch:
    number: int
    source: str
    adapter: str
    summary: SavedBatch


@dataclass(frozen=True)
class Run:
    item: int
    group: int
    revision: int
    created: int
    input_id: str | None
    attempt: Attempt

    def expose(self, db: sqlite3.Connection) -> None:
        policy.expose(db, self.group, self.item, self.revision, context_incomplete=True)


def batches(db: sqlite3.Connection) -> dict[str, Batch]:
    rows = db.execute("""
        SELECT b.id,b.source,b.adapter,b.file_fingerprint,b.mapping_fingerprint,b.filename,
               h.versions,count(DISTINCT CASE WHEN g.split='development' AND NOT g.retired
                                              THEN i.id END) AS visible,
               count(DISTINCT i.id)
        FROM batches b JOIN fragments f ON f.batch_id=b.id
        JOIN items i ON i.id=f.item_id JOIN input_groups g ON g.id=i.group_id
        JOIN batch_history h ON h.id=(SELECT max(id) FROM batch_history WHERE batch_id=b.id)
        WHERE b.split='development' AND h.split='development'
        GROUP BY b.id HAVING visible>0 ORDER BY b.id
    """)
    result: dict[str, Batch] = {}
    for number, source, adapter, file, mapping, name, versions, visible, total in rows:
        key = fingerprint([source, file, mapping])
        named = visible == total and "/" not in name and "\\" not in name and name.isprintable()
        summary = SavedBatch(
            id=key,
            source=safe_text(source, limit=512),
            attempts=visible,
            filename=safe_text(name, limit=256) if named else "",
            versions=version_fields(versions) if visible == total else {},
        )
        result[key] = Batch(number, source, adapter, summary)
    return result


def selected_batches(db: sqlite3.Connection, spec: BatchPair) -> tuple[Batch, Batch]:
    available = batches(db)
    left, right = available.get(spec.before), available.get(spec.after)
    if not left or not right or left == right or left.source != right.source:
        raise ReviewError("Choose two available batches from the same source.")
    return left, right


def current_labels(db: sqlite3.Connection) -> dict[str, Label]:
    state = read_queue(db)
    revisions = {item.id: item.revision for item in state.items}
    return {
        label.execution: label
        for label in state.history
        if not label.reversed
        and label.mode == 0
        and label.revision == revisions.get(label.execution)
    }


def observed_item(db: sqlite3.Connection, batch: int, item: int) -> Item | None:
    factory = db.row_factory
    try:
        record = read_development_item(db, item, bounded=True)
    except DetailUnavailable:
        return None
    finally:
        db.row_factory = factory
    if not record or record.retired or record.ambiguous or record.conflicting:
        return None
    facts = tuple(f for f in record.facts if batch in f.batches)
    return replace(record, facts=facts)


def _trace_state(db: sqlite3.Connection, batch: int, item: int) -> OutcomeState:
    record = observed_item(db, batch, item)
    if not record:
        return "unresolved"
    _, spans, conflicts = resolved_trace(record)
    if conflicts is not False:
        return "unresolved"
    calls = model_turn([span for span, _ in spans], handoffs=True)
    if not calls:
        return "missing"
    if calls[-1].status == "error":
        return "error"
    return "response" if reply_text(calls[-1].fields) is not None else "missing"


# Require a contribution in this batch. Later exports can enrich the same item.
_RUNS = """
    WITH selected AS (
        SELECT id,item_id FROM fragments WHERE batch_id=:batch
        AND (:key IS NULL OR item_id=(SELECT item_id FROM ui_item_keys WHERE key=:key))
    ), observed AS (
        SELECT DISTINCT f.item_id, c.fact_id FROM selected f
        JOIN contributions c ON c.fragment_id=f.id
    ), identities AS (
        SELECT a.item_id,CASE WHEN count(*)=1 AND length(CAST(a.value AS BLOB))<=4096
                            THEN a.value END AS identity
        FROM observed o JOIN active_inputs a ON a.id=o.fact_id
        WHERE a.field='["input_id"]' GROUP BY a.item_id
    ), outcomes AS (
        SELECT f.item_id, CASE WHEN count(*)=1 AND NOT json_extract(f.value,'$.truncated')
                              THEN json_extract(f.value,'$.state') END AS state
        FROM observed o JOIN effective_facts f ON f.id=o.fact_id
        LEFT JOIN current_resolutions r ON r.item_id=f.item_id AND r.field=f.field
        WHERE f.field='["outcome"]' AND (r.fact_id IS NULL OR r.fact_id=f.id) GROUP BY f.item_id
    )
    SELECT i.id,i.group_id,i.revision,i.created,a.identity,k.key,
           CASE WHEN length(CAST(i.execution_id AS BLOB))<=4096 THEN i.execution_id END,
           i.conflicting OR i.needs_confirmation OR i.provisional, o.state
    FROM (SELECT DISTINCT item_id FROM selected) f
    JOIN reviewed_items i ON i.id=f.item_id JOIN ui_item_keys k ON k.item_id=i.id
    LEFT JOIN identities a ON a.item_id=i.id LEFT JOIN outcomes o ON o.item_id=i.id
    WHERE i.split='development' AND NOT i.retired ORDER BY i.id
"""


def runs(
    db: sqlite3.Connection,
    batch: Batch,
    labels: dict[str, Label],
    *,
    item_key: str | None = None,
    inputs: tuple[str, str] | None = None,
) -> dict[str, Run]:
    result: dict[str, Run] = {}
    for row in db.execute(_RUNS, {"batch": batch.number, "key": item_key}):
        item, group, revision, created, identity, key, execution, blocked, state = row
        if inputs is not None and identity not in inputs:
            continue
        if blocked or not execution or not identity:
            state = "unresolved"
        elif batch.adapter != ADAPTER:
            state = _trace_state(db, batch.number, item)
        label = labels.get(key)
        attempt = Attempt(
            key=key,
            execution=execution,
            state=state or "unresolved",
            review=label.value if label and label.value in ("Pass", "Fail", "Defer") else None,
        )
        result[key] = Run(item, group, revision, created, identity, attempt)
    return result
