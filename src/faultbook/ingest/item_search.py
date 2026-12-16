import json
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import islice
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
SELECT k.key, i.id, i.group_id, i.revision, substr(i.source,1,512),
       CASE WHEN length(CAST(i.execution_id AS BLOB)) <= :budget THEN i.execution_id END,
       (SELECT CASE WHEN count(*)=1 AND length(CAST(a.value AS BLOB)) <= :budget
                    THEN a.value END
        FROM active_inputs a WHERE a.item_id=i.id AND a.field='["input"]'),
       (SELECT CASE WHEN count(*)=1 THEN json_extract(f.value,'$.state') END
        FROM effective_facts f
        LEFT JOIN current_resolutions r ON r.item_id=f.item_id AND r.field=f.field
        WHERE f.item_id=i.id AND f.field='["outcome"]'
          AND (r.fact_id IS NULL OR r.fact_id=f.id)),
       i.conflicting OR EXISTS (
           SELECT 1 FROM current_resolutions r
           WHERE r.item_id=i.id AND withheld_step(r.field)
       ),
       i.needs_confirmation OR i.provisional OR i.retired
FROM reviewed_items i JOIN ui_item_keys k ON k.item_id=i.id
WHERE i.split='development' ORDER BY i.id
"""


def _preview(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = json.loads(raw)
    text = value if isinstance(value, str) else raw
    text = text.encode("utf-8", "backslashreplace").decode()
    return text if len(text) <= _PREVIEW_LENGTH else text[:_PREVIEW_LENGTH] + "…"


def _withheld_step(field: str) -> bool:
    return withheld_step_decision(tuple(json.loads(field)))


def _matches(
    db: sqlite3.Connection, search: str, selection: ItemFilter
) -> Iterator[tuple[ItemSummary, int, int, int]]:
    db.create_function("withheld_step", 1, _withheld_step, deterministic=True)
    needle = search.strip().casefold()
    for row in db.execute(_SUMMARIES, {"budget": _MAX_JSON_BYTES}):
        key, item, group, revision, source, execution, prompt, outcome, conflict, review = row
        state = outcome or "unresolved"
        if selection == "conflict" and not conflict:
            continue
        if selection == "review" and not (conflict or review):
            continue
        if selection not in ("all", "conflict", "review", state):
            continue
        producer, preview = _preview(execution), _preview(prompt)
        if needle and not any(needle in s.casefold() for s in (source, producer, preview) if s):
            continue
        summary = ItemSummary(
            key, source, producer, preview, state, bool(conflict), bool(review or conflict)
        )
        yield summary, group, item, revision


def search_items(database: UiDatabase, search: str, selection: ItemFilter, page: int) -> ItemPage:
    start = page * _PAGE_SIZE
    with database.read_connection() as db:
        rows = list(islice(_matches(db, search, selection), start, start + _PAGE_SIZE + 1))
    visible = rows[:_PAGE_SIZE]
    if visible:
        with database.transaction() as db:
            placeholders = ",".join("?" for _ in visible)
            still_dev = {
                item_id
                for (item_id,) in db.execute(
                    f"""SELECT i.id FROM items i JOIN input_groups g ON g.id = i.group_id
                        WHERE i.id IN ({placeholders}) AND g.split = 'development'""",
                    tuple(row[2] for row in visible),
                )
            }
            visible = [row for row in visible if row[2] in still_dev]
            for _, group, item, revision in visible:
                policy.expose(db, group, item, revision, context_incomplete=True)
    return ItemPage([row[0] for row in visible], more=len(rows) > _PAGE_SIZE)
