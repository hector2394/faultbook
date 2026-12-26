import json
import sqlite3

from faultbook.api.evidence_models import (
    EvidenceHistory,
    EvidenceSource,
    HistoricalEvidence,
    SelectionProvenance,
)
from faultbook.api.evidence_projection import label_for, observed_value, safe_text, step_id_for
from faultbook.api.models import EvidenceFact, EvidenceValue
from faultbook.ingest import policy
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.records import Json
from faultbook.ingest.ui_evidence import (
    EvidenceUnavailable,
    history_key,
    history_provenance,
    visible_item,
)

_HISTORY_LIMIT = 24
_FACT_LIMIT = 64
_MAX_VALUE_BYTES = 16 * 1024
_VERSION_FIELDS = frozenset({"producer", "model", "prompt", "code", "tools", "dataset"})
_PROVENANCE = """
h.id,b.id,substr(b.source,1,512),substr(b.filename,1,512),substr(b.adapter,1,128),
substr(h.origin,1,512),
CASE WHEN length(CAST(h.versions AS BLOB))<=4096 THEN h.versions ELSE '{}' END,
CASE WHEN length(CAST(h.selection AS BLOB))<=2048 THEN h.selection ELSE 'null' END
"""


def history(database: UiDatabase, key: str) -> EvidenceHistory:
    with database.transaction() as db:
        item = visible_item(db, key)
        rows = db.execute(
            f"""SELECT {_PROVENANCE}
                FROM (SELECT DISTINCT batch_id FROM fragments WHERE item_id=?
                      ORDER BY batch_id LIMIT ?) f
                JOIN batches b ON b.id=f.batch_id JOIN batch_history h ON h.batch_id=b.id
                ORDER BY h.id LIMIT ?""",
            (item.id, _HISTORY_LIMIT + 1, _HISTORY_LIMIT + 1),
        ).fetchall()
        entries = [_source(db, item.id, row)[0] for row in rows[:_HISTORY_LIMIT]]
        if entries:
            policy.expose(db, item.group, item.id, item.revision, choices_shown=False)
        return EvidenceHistory(entries=entries, truncated=len(rows) > _HISTORY_LIMIT)


def historical_evidence(database: UiDatabase, key: str, entry: str) -> HistoricalEvidence:
    with database.transaction() as db:
        item = visible_item(db, key)
        provenance = history_provenance(db, item.id, entry)
        row = db.execute(
            f"""SELECT {_PROVENANCE} FROM batch_history h JOIN batches b ON b.id=h.batch_id
                WHERE h.id=? AND EXISTS(
                  SELECT 1 FROM fragments f WHERE f.item_id=? AND f.batch_id=b.id
                )""",
            (provenance, item.id),
        ).fetchone()
        if row is None:
            raise EvidenceUnavailable
        source, batch = _source(db, item.id, row)
        facts, truncated = _observations(db, item.id, batch)
        execution: Json = json.loads(item.execution) if item.execution is not None else None
        input_id = _observed_input_id(db, item.id, batch)
        # A second export of unchanged facts creates a batch without a new revision.
        revision = db.execute(
            "SELECT max(first_batch) FROM facts WHERE item_id=? AND first_batch<=?",
            (item.id, batch),
        ).fetchone()[0]
        if revision is None:
            raise EvidenceUnavailable
        policy.expose(db, item.group, item.id, revision, context_incomplete=True)
        return HistoricalEvidence(
            entry=source,
            facts=facts,
            input_id=input_id,
            execution_id=observed_value(("execution_id",), execution)
            if isinstance(execution, str) or type(execution) is int
            else None,
            truncated=truncated,
        )


def source_for_batch(db: sqlite3.Connection, item: int, batch: int) -> EvidenceSource | None:
    row = db.execute(
        f"""SELECT {_PROVENANCE} FROM batch_history h JOIN batches b ON b.id=h.batch_id
            WHERE b.id=? AND EXISTS(
              SELECT 1 FROM fragments f WHERE f.item_id=? AND f.batch_id=b.id
            ) ORDER BY h.id LIMIT 1""",
        (batch, item),
    ).fetchone()
    return _source(db, item, row)[0] if row is not None else None


def _source(
    db: sqlite3.Connection,
    item: int,
    row: tuple[int, int, str, str, str, str | None, str, str],
) -> tuple[EvidenceSource, int]:
    provenance, batch, source, filename, adapter, origin, versions, selection = row
    if "/" in filename or "\\" in filename or not filename.isprintable():
        filename = ""
    return (
        EvidenceSource(
            id=history_key(db, item, provenance),
            source=safe_text(source, limit=256),
            filename=safe_text(filename, limit=256) if filename else None,
            adapter=safe_text(adapter, limit=128),
            origin=safe_text(origin, limit=256) if origin is not None else None,
            versions=version_fields(versions),
            selection=_selection(selection),
        ),
        batch,
    )


def version_fields(encoded: str) -> dict[str, str]:
    try:
        version: Json = json.loads(encoded)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(version, dict):
        return {}
    return {
        label: safe_text(value, limit=128)
        for label in sorted(_VERSION_FIELDS)
        if isinstance(value := version.get(label), str) and value
    }


def _selection(encoded: str) -> SelectionProvenance | None:
    try:
        record: Json = json.loads(encoded)
    except (ValueError, RecursionError):
        return None
    method = record.get("method") if isinstance(record, dict) else record
    if method not in ("unknown", "challenge", "random"):
        return None
    return SelectionProvenance(
        method=method,
        owner_declared=isinstance(record, dict) and record.get("verification") == "owner_declared",
    )


def _observed_input_id(db: sqlite3.Connection, item: int, batch: int) -> EvidenceValue | None:
    rows = db.execute(
        """SELECT CASE WHEN length(CAST(f.value AS BLOB))<=? THEN f.value END
           FROM facts f WHERE f.item_id=? AND f.field='["input_id"]'
           AND EXISTS(SELECT 1 FROM contributions c JOIN fragments loc ON loc.id=c.fragment_id
                      WHERE c.fact_id=f.id AND loc.item_id=? AND loc.batch_id=?)
           LIMIT 2""",
        (_MAX_VALUE_BYTES, item, item, batch),
    ).fetchall()
    if len(rows) != 1 or rows[0][0] is None:
        return None
    identity: Json = json.loads(rows[0][0])
    if not isinstance(identity, str) and type(identity) is not int:
        return None
    rendered = observed_value(("input_id",), identity)
    return rendered if not rendered.truncated else None


def _observations(db: sqlite3.Connection, item: int, batch: int) -> tuple[list[EvidenceFact], bool]:
    rows = db.execute(
        """SELECT f.field, CASE WHEN length(CAST(f.value AS BLOB))<=? THEN f.value END
           FROM facts f WHERE f.item_id=?
             AND (f.field IN ('["input"]','["reference"]','["outcome"]')
                  OR f.field LIKE '["steps",%'
                  OR f.field LIKE '["parts",%')
             AND EXISTS (SELECT 1 FROM contributions c JOIN fragments loc ON loc.id=c.fragment_id
                         WHERE c.fact_id=f.id AND loc.item_id=? AND loc.batch_id=?)
           ORDER BY CASE WHEN f.field LIKE '["parts",%' THEN length(f.field) ELSE 0 END,
                    f.field,f.digest LIMIT ?""",
        (_MAX_VALUE_BYTES, item, item, batch, _FACT_LIMIT + 1),
    ).fetchall()
    facts: list[EvidenceFact] = []
    truncated = len(rows) > _FACT_LIMIT
    for field, value in rows[:_FACT_LIMIT]:
        path = tuple(json.loads(field))
        label = label_for(path)
        if label is None:
            continue
        if value is None:
            truncated = True
            continue
        projected = observed_value(path, json.loads(value))
        truncated |= projected.truncated
        facts.append(EvidenceFact(label=label, step_id=step_id_for(path), value=projected))
    return facts, truncated
