import sqlite3

from pydantic import BaseModel, TypeAdapter


class BlindSnapshot(BaseModel):
    version: int
    labels: list[int]


_SNAPSHOT = TypeAdapter(BlindSnapshot | list[int])


def blind_snapshots(db: sqlite3.Connection) -> dict[int, BlindSnapshot]:
    snapshots: dict[int, BlindSnapshot] = {}
    for group, raw in db.execute("""
        SELECT DISTINCT g.policy_id,r.blind_labels FROM judge_results r
        JOIN json_each(coalesce(json_extract(r.blind_labels,'$.labels'),r.blind_labels)) label
        JOIN review_events e ON e.id=label.value
        JOIN items i ON i.id=e.item_id JOIN input_groups g ON g.id=i.group_id
        WHERE r.revealed IS NOT NULL AND g.split='development' AND NOT g.retired
    """):
        saved = _SNAPSHOT.validate_json(raw)
        # Early local runs kept only the active label IDs.
        if isinstance(saved, list):
            saved = BlindSnapshot(version=max(saved), labels=saved)
        # Linked inputs can have distinct first reveals within the same second.
        if group not in snapshots or saved.version < snapshots[group].version:
            snapshots[group] = saved
    return snapshots
