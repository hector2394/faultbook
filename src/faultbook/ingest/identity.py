import sqlite3

from faultbook.ingest.policy import record_event, share_policy
from faultbook.ingest.records import ABSENT, Record, canonical, fingerprint


def identify(db: sqlite3.Connection, source: str, digest: str, row: Record) -> int:
    execution = canonical(row.execution_id) if row.execution_id is not None else None
    anonymous = None if execution else canonical([digest, row.location.line, row.location.pointer])
    item = db.execute(
        """SELECT id, group_id FROM items WHERE source = ?
           AND (execution_id = ? OR anonymous_location = ?)""",
        (source, execution, anonymous),
    ).fetchone()
    keys = _keys(row)
    groups = _matching_groups(db, keys)
    if item:
        groups.add(item[1])
    group = _combine(db, groups)
    _add_keys(db, group, keys)
    if item:
        return item[0]
    return db.execute(
        """INSERT INTO items(group_id, source, execution_id, anonymous_location)
           VALUES (?, ?, ?, ?) RETURNING id""",
        (group, source, execution, anonymous),
    ).fetchone()[0]


def _keys(row: Record) -> list[tuple[str, str]]:
    keys: list[tuple[str, str]] = []
    if row.input_id is not None:
        keys.append(("id", fingerprint(row.input_id)))
    if row.input is not ABSENT:
        keys.append(("content", fingerprint(row.input)))
    return keys


def _matching_groups(db: sqlite3.Connection, keys: list[tuple[str, str]]) -> set[int]:
    groups: set[int] = set()
    for key in keys:
        found = db.execute("SELECT group_id FROM input_keys WHERE kind = ? AND digest = ?", key)
        groups.update(group for (group,) in found)
    return groups


def _add_keys(db: sqlite3.Connection, group: int, keys: list[tuple[str, str]]) -> None:
    for kind, token in keys:
        db.execute(
            "INSERT INTO input_keys VALUES (?, ?, ?) ON CONFLICT(kind, digest) DO NOTHING",
            (kind, token, group),
        )
    if db.execute(
        "SELECT kind FROM input_keys WHERE group_id = ? GROUP BY kind HAVING count(*) > 1",
        (group,),
    ).fetchone():
        db.execute("UPDATE input_groups SET ambiguous = 1 WHERE id = ?", (group,))


def _combine(db: sqlite3.Connection, groups: set[int]) -> int:
    if not groups:
        group: int = db.execute("INSERT INTO group_ids DEFAULT VALUES RETURNING id").fetchone()[0]
        db.execute(
            "INSERT INTO input_groups(id, split, policy_id) VALUES (?, 'development', ?)",
            (group, group),
        )
        return group
    target = min(groups)
    if len(groups) > 1:
        share_policy(db, groups)
        for other in sorted(groups - {target}):
            _merge(db, target, other)
    return target


def _merge(db: sqlite3.Connection, target: int, other: int) -> None:
    db.execute(
        """UPDATE input_groups SET ambiguous = max(ambiguous,
           (SELECT ambiguous FROM input_groups WHERE id = ?)) WHERE id = ?""",
        (other, target),
    )
    for table in ("items", "input_keys", "group_events"):
        db.execute(f"UPDATE {table} SET group_id = ? WHERE group_id = ?", (target, other))
    db.execute(
        "UPDATE group_ids SET merged_into = ? WHERE id = ? OR merged_into = ?",
        (target, other, other),
    )
    db.execute("DELETE FROM input_groups WHERE id = ?", (other,))
    record_event(db, target, "link", str(other))


def flag_anonymous_matches(db: sqlite3.Connection, batch: int, *, replay: bool) -> None:
    # Only cross-file matches can suppress a new run. Other ambiguities still need review.
    db.execute("CREATE TEMP TABLE anonymous_matches (group_id INTEGER PRIMARY KEY)")
    if replay:
        return
    db.execute(
        """INSERT INTO anonymous_matches SELECT id FROM input_groups WHERE id IN (
             SELECT i.group_id FROM items i JOIN fragments f ON f.item_id = i.id
             WHERE f.batch_id = ?
        ) AND EXISTS (
             SELECT 1 FROM items WHERE group_id = input_groups.id AND execution_id IS NULL
        ) AND EXISTS (
             SELECT 1 FROM items i JOIN fragments f ON f.item_id = i.id
             JOIN batches b ON b.id = f.batch_id WHERE i.group_id = input_groups.id
             GROUP BY b.source, b.file_fingerprint LIMIT 1 OFFSET 1
        )""",
        (batch,),
    )
    db.execute(
        """UPDATE input_groups SET ambiguous = 1
           WHERE id IN (SELECT group_id FROM anonymous_matches)"""
    )
