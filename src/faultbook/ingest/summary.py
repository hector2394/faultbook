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
WITH candidates AS (
    SELECT i.id, g.policy_id, f.line, i.execution_id
    FROM fragments f JOIN items i ON i.id = f.item_id
    JOIN input_groups g ON g.id = i.group_id
    WHERE f.batch_id = :batch AND g.ambiguous
          AND g.split = 'development' AND NOT :replay
), earlier_locations AS (
    SELECT DISTINCT g.policy_id, f.line, i.execution_id IS NULL AS anonymous,
           b.line_delimited AND current.line_delimited AS independent_lines,
           b.file_fingerprint = current.file_fingerprint AS same_file
    FROM input_groups g JOIN items i ON i.group_id = g.id
    JOIN fragments f ON f.item_id = i.id JOIN batches b ON b.id = f.batch_id
    JOIN batches current ON current.id = :batch AND current.source = b.source
    WHERE f.batch_id < :batch AND g.policy_id IN (SELECT policy_id FROM candidates)
), possible_replays AS (
    SELECT id FROM candidates
    WHERE policy_id IN (
        SELECT policy_id FROM earlier_locations WHERE same_file AND NOT independent_lines
    ) OR (policy_id, line) IN (
        SELECT policy_id, line FROM earlier_locations WHERE same_file AND independent_lines
    ) OR policy_id IN (
        SELECT policy_id FROM earlier_locations WHERE NOT same_file AND anonymous
    ) OR (execution_id IS NULL AND policy_id IN (
        SELECT policy_id FROM earlier_locations WHERE NOT same_file
    ))
),
"""

_CLASSIFY = """
affected AS (
    SELECT CASE WHEN split != 'development' THEN 'restricted'
                WHEN :replay OR effective_revision < :batch THEN 'unchanged'
                WHEN conflicting THEN 'conflicting'
                WHEN created < :batch THEN 'enriched'
                WHEN needs_confirmation AND id IN possible_replays THEN 'pending'
                ELSE 'new' END AS status,
           CASE WHEN split = 'development'
                THEN provisional OR needs_confirmation OR conflicting END AS unresolved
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
