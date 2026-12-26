import sqlite3
from itertools import chain

from pydantic import BaseModel, TypeAdapter


class BlindSnapshot(BaseModel):
    version: int
    labels: list[int]


_SNAPSHOT = TypeAdapter(BlindSnapshot | list[int])


def blind_snapshots(db: sqlite3.Connection, *, mode: int | None = None) -> dict[int, BlindSnapshot]:
    snapshots: dict[int, BlindSnapshot] = {}
    # Reruns of an input share a label snapshot. Expand each distinct snapshot once.
    rows = db.execute(
        """
        WITH saved AS (
            SELECT DISTINCT blind_labels FROM judge_results
            WHERE revealed IS NOT NULL AND (:mode IS NULL OR run IN (
                SELECT j.id FROM judge_runs j JOIN judge_revisions c ON c.id=j.candidate
                WHERE c.mode=:mode
            ))
        )
        SELECT DISTINCT g.policy_id,s.blind_labels FROM saved s
        JOIN json_each(coalesce(json_extract(s.blind_labels,'$.labels'),s.blind_labels)) label
        JOIN review_events e ON e.id=label.value
        JOIN items i ON i.id=e.item_id JOIN input_groups g ON g.id=i.group_id
        WHERE g.split='development' AND NOT g.retired
        """,
        {"mode": mode},
    )
    if db.execute("PRAGMA user_version").fetchone()[0] >= 28:
        external = db.execute("""
            SELECT DISTINCT g.policy_id,v.blind_labels FROM external_reviews v
            JOIN json_each(json_extract(v.blind_labels,'$.labels')) label
            JOIN review_events e ON e.id=label.value
            JOIN items i ON i.id=e.item_id JOIN input_groups g ON g.id=i.group_id
            WHERE g.split='development' AND NOT g.retired
        """)
        rows = chain(rows, external)
    for group, raw in rows:
        saved = _SNAPSHOT.validate_json(raw)
        # Early local runs kept only the active label IDs.
        if isinstance(saved, list):
            saved = BlindSnapshot(version=max(saved), labels=saved)
        # Linked inputs can have distinct first reveals within the same second.
        if group not in snapshots or saved.version < snapshots[group].version:
            snapshots[group] = saved
    return snapshots
