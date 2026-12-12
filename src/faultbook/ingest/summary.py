"""Summarize development evidence without counting an uncertain replay twice."""

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Summary:
    new: int
    unchanged: int
    enriched: int
    conflicting: int
    unresolved: int
    restricted: int
    replay: bool


_MATCHES = """
WITH pending_inputs AS (
    SELECT group_id,source FROM reviewed_items
    WHERE needs_confirmation AND execution_id IS NULL
      AND id IN (SELECT item_id FROM fragments WHERE batch_id=:batch)
),
"""

_CLASSIFY = """
affected AS (
    SELECT CASE WHEN split != 'development' THEN 'restricted'
                WHEN :replay OR effective_revision < :batch THEN 'unchanged'
                WHEN conflicting THEN 'conflicting'
                WHEN created < :batch THEN 'enriched'
                WHEN needs_confirmation AND EXISTS (
                    SELECT 1 FROM possible_matches p
                    JOIN fragments earlier ON earlier.item_id=p.other
                    WHERE p.candidate=reviewed_items.id AND earlier.batch_id<:batch
                ) THEN 'pending'
                ELSE 'new' END AS status,
           CASE WHEN split = 'development'
                THEN provisional OR needs_confirmation OR conflicting
                     OR (group_id,source) IN pending_inputs END AS unresolved
    FROM reviewed_items WHERE id IN (SELECT item_id FROM fragments WHERE batch_id = :batch)
)
"""

_COUNTS = """
SELECT count(*) FILTER (WHERE status = 'new') AS new,
       count(*) FILTER (WHERE status = 'unchanged') AS unchanged,
       count(*) FILTER (WHERE status = 'enriched') AS enriched,
       count(*) FILTER (WHERE status = 'conflicting') AS conflicting,
       count(*) FILTER (WHERE unresolved) AS unresolved,
       count(*) FILTER (WHERE status = 'restricted') AS restricted FROM affected
"""


def summarize(db: sqlite3.Connection, batch: int, *, replay: bool) -> Summary:
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    counts = cursor.execute(
        _MATCHES + _CLASSIFY + _COUNTS, {"batch": batch, "replay": replay}
    ).fetchone()
    return Summary(**dict(counts), replay=replay)
