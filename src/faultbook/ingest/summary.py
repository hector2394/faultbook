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


def summarize(db: sqlite3.Connection, batch: int, *, replay: bool) -> Summary:
    # Line zero covers the entire file. Real fragment lines start at one.
    counts = db.execute(
        """WITH anonymous AS (
            SELECT i.id, g.policy_id, f.line
            FROM fragments f JOIN items i ON i.id = f.item_id
            JOIN input_groups g ON g.id = i.group_id
            WHERE f.batch_id = :batch AND i.execution_id IS NULL AND g.ambiguous
                  AND g.split = 'development' AND NOT :replay
        ), prior AS (
            SELECT DISTINCT g.policy_id,
                   CASE WHEN b.source = current.source
                             AND b.file_fingerprint = current.file_fingerprint
                             AND b.line_delimited AND current.line_delimited
                        THEN f.line ELSE 0 END AS line
            FROM input_groups g JOIN items i ON i.group_id = g.id
            JOIN fragments f ON f.item_id = i.id JOIN batches b ON b.id = f.batch_id
            JOIN batches current ON current.id = :batch
            WHERE f.batch_id < :batch AND g.policy_id IN (SELECT policy_id FROM anonymous)
        ), pending AS (
            SELECT id FROM anonymous
            WHERE (policy_id, 0) IN prior OR (policy_id, line) IN prior
        ), affected AS (
            SELECT CASE WHEN split != 'development' THEN 'restricted'
                        WHEN :replay OR revision < :batch THEN 'unchanged'
                        WHEN conflicting THEN 'conflicting'
                        WHEN created < :batch THEN 'enriched'
                        WHEN id IN pending THEN 'pending'
                        ELSE 'new' END AS status,
                   CASE WHEN split = 'development'
                        THEN provisional OR ambiguous OR conflicting END AS unresolved
            FROM item_state WHERE id IN (SELECT item_id FROM fragments WHERE batch_id = :batch)
        )
        SELECT count(*) FILTER (WHERE status = 'new'), count(*) FILTER (WHERE status = 'unchanged'),
               count(*) FILTER (WHERE status = 'enriched'),
               count(*) FILTER (WHERE status = 'conflicting'),
               count(*) FILTER (WHERE unresolved),
               count(*) FILTER (WHERE status = 'restricted') FROM affected""",
        {"batch": batch, "replay": replay},
    ).fetchone()
    return Summary(*counts, replay=replay)
