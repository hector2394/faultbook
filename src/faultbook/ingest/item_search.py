import json
import sqlite3
from dataclasses import dataclass
from typing import Literal

from faultbook.ingest import policy
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.ui_evidence import withheld_step_decision

_PAGE_SIZE = 25
_PREVIEW_LENGTH = 180
_MAX_JSON_BYTES = 16 * 1024

type OutcomeState = Literal["response", "error", "missing", "unresolved"]
type ItemFilter = Literal["all", "conflict", "review"] | OutcomeState


@dataclass(frozen=True)
class ItemSummary:
    id: str
    source: str
    execution_id: str | None
    input: str | None
    outcome: OutcomeState
    conflicting: bool
    needs_review: bool


@dataclass(frozen=True)
class ItemPage:
    items: list[ItemSummary]
    more: bool


# Keep the preview independent of trace size. Never choose between disputed values.
_SUMMARIES = """
WITH previews AS (
SELECT k.key, i.id, i.group_id, i.revision, substr(i.source,1,512) AS source,
       CASE WHEN length(CAST(i.execution_id AS BLOB)) <= :budget
            THEN i.execution_id END AS producer,
       (SELECT CASE WHEN count(*)=1 AND length(CAST(a.value AS BLOB)) <= :budget
                    THEN a.value END
        FROM active_inputs a WHERE a.item_id=i.id AND a.field='["input"]') AS prompt,
       (SELECT CASE WHEN count(*)=1 THEN json_extract(f.value,'$.state') END
        FROM effective_facts f
        LEFT JOIN current_resolutions r ON r.item_id=f.item_id AND r.field=f.field
        WHERE f.item_id=i.id AND f.field='["outcome"]'
          AND (r.fact_id IS NULL OR r.fact_id=f.id)) AS outcome,
       -- The field index rules out conflicts before we inspect large values and resolutions.
       CASE WHEN EXISTS (
           SELECT 1 FROM facts WHERE item_id=i.id GROUP BY field HAVING count(*)>1
       ) THEN i.conflicting ELSE 0 END OR EXISTS (
           SELECT 1 FROM current_resolutions r
           WHERE r.item_id=i.id AND withheld_step(r.field)
       ) AS conflict,
       i.needs_confirmation OR i.provisional OR i.retired AS review
FROM reviewed_items i JOIN ui_item_keys k ON k.item_id=i.id
WHERE i.split='development'
)
SELECT * FROM previews WHERE (:empty OR matches_preview(source, producer, prompt))
"""
_FILTERS = {
    "all": "",
    "conflict": " AND conflict",
    "review": " AND (conflict OR review)",
}
_PAGE = f" ORDER BY id LIMIT {_PAGE_SIZE + 1} OFFSET :start"


def _preview(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = json.loads(raw)
    text = value if isinstance(value, str) else raw
    text = text.encode("utf-8", "backslashreplace").decode()
    return text if len(text) <= _PREVIEW_LENGTH else text[:_PREVIEW_LENGTH] + "…"


def _withheld_step(field: str) -> bool:
    return withheld_step_decision(tuple(json.loads(field)))


def search_items(database: UiDatabase, search: str, selection: ItemFilter, page: int) -> ItemPage:
    needle = search.strip().casefold()

    def matches(source: str, producer: str | None, prompt: str | None) -> bool:
        return needle in source.casefold() or any(
            needle in text.casefold() for raw in (producer, prompt) if (text := _preview(raw))
        )

    with database.read_connection() as db:
        db.row_factory = sqlite3.Row
        db.create_function("withheld_step", 1, _withheld_step, deterministic=True)
        db.create_function("matches_preview", 3, matches, deterministic=True)
        condition = _FILTERS.get(selection, " AND coalesce(outcome, 'unresolved') = :selection")
        rows = db.execute(
            _SUMMARIES + condition + _PAGE,
            {
                "budget": _MAX_JSON_BYTES,
                "empty": not needle,
                "selection": selection,
                "start": page * _PAGE_SIZE,
            },
        ).fetchall()
    visible = rows[:_PAGE_SIZE]
    if visible:
        with database.transaction() as db:
            placeholders = ",".join("?" for _ in visible)
            still_dev = {
                item_id
                for (item_id,) in db.execute(
                    f"""SELECT i.id FROM items i JOIN input_groups g ON g.id = i.group_id
                        WHERE i.id IN ({placeholders}) AND g.split = 'development'""",
                    tuple(row["id"] for row in visible),
                )
            }
            visible = [row for row in visible if row["id"] in still_dev]
            for row in visible:
                policy.expose(
                    db, row["group_id"], row["id"], row["revision"], context_incomplete=True
                )
    items = [
        ItemSummary(
            row["key"],
            row["source"],
            _preview(row["producer"]),
            _preview(row["prompt"]),
            row["outcome"] or "unresolved",
            bool(row["conflict"]),
            bool(row["review"] or row["conflict"]),
        )
        for row in visible
    ]
    return ItemPage(items, more=len(rows) > _PAGE_SIZE)
