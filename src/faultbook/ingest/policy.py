import sqlite3

from faultbook.ingest.records import SPLITS, Batch, Split, canonical


def record_import(db: sqlite3.Connection, batch_id: int, batch: Batch) -> None:
    latest = db.execute(
        """SELECT origin, versions, selection, split FROM batch_history
           WHERE batch_id = ? ORDER BY id DESC LIMIT 1""",
        (batch_id,),
    ).fetchone()
    selection = canonical(batch.selection)
    current = (batch.origin, canonical(batch.versions), selection, batch.split)
    if current != latest:
        db.execute(
            """INSERT INTO batch_history(batch_id, origin, versions, selection, split)
               VALUES (?, ?, ?, ?, ?)""",
            (batch_id, *current),
        )
    if latest is None or latest[2] != selection:
        db.execute(
            """INSERT INTO group_events(group_id, batch_id, kind, detail)
               SELECT DISTINCT i.group_id, f.batch_id, 'selection', ?
               FROM fragments f JOIN items i ON i.id = f.item_id WHERE f.batch_id = ?""",
            (selection, batch_id),
        )
    for (group,) in db.execute(
        """SELECT min(i.group_id) FROM fragments f JOIN items i ON i.id = f.item_id
           JOIN input_groups g ON g.id = i.group_id WHERE f.batch_id = ? GROUP BY g.policy_id""",
        (batch_id,),
    ):
        reserve(db, group, batch.split, "import", batch_id)


def _policy_id(db: sqlite3.Connection, group: int) -> int:
    return db.execute("SELECT policy_id FROM input_groups WHERE id = ?", (group,)).fetchone()[0]


def protect_matches(db: sqlite3.Connection, groups: set[int]) -> None:
    share_policy(db, groups)
    db.executemany("UPDATE input_groups SET ambiguous = 1 WHERE id = ?", ((g,) for g in groups))


def share_policy(db: sqlite3.Connection, groups: set[int]) -> None:
    policies = {_policy_id(db, group) for group in groups}
    if len(policies) < 2:
        return
    target = min(policies)
    for other in policies - {target}:
        db.execute("UPDATE input_groups SET policy_id = ? WHERE policy_id = ?", (target, other))
    rows = db.execute(
        "SELECT id, split, exposed, retired FROM input_groups WHERE policy_id = ?", (target,)
    ).fetchall()
    if any(exposed for _, _, exposed, _ in rows):
        db.execute("UPDATE input_groups SET exposed = 1 WHERE policy_id = ?", (target,))
    if any(retired for _, _, _, retired in rows):
        for member, _, _, retired in rows:
            if not retired:
                _retire(db, member, "linked input")
    strictest = max((split for _, split, _, _ in rows), key=SPLITS.index)
    reserve(db, min(groups), strictest, "linked input")


def reserve(
    db: sqlite3.Connection, group: int, split: Split, reason: str, batch: int | None = None
) -> None:
    policy = _policy_id(db, group)
    rows = db.execute(
        "SELECT id, split, exposed, retired FROM input_groups WHERE policy_id = ?", (policy,)
    ).fetchall()
    for member, current, exposed, retired in rows:
        if SPLITS.index(split) > SPLITS.index(current):
            db.execute("UPDATE input_groups SET split = ? WHERE id = ?", (split, member))
            record_event(db, member, split, reason, batch)
        if exposed and not retired and (current != "development" or split != "development"):
            _retire(db, member, "development exposure")


def _retire(db: sqlite3.Connection, group: int, reason: str) -> None:
    db.execute("UPDATE input_groups SET retired = 1 WHERE id = ?", (group,))
    record_event(db, group, "retirement", reason)


def retire(db: sqlite3.Connection, group: int, reason: str) -> None:
    for (member,) in db.execute(
        "SELECT id FROM input_groups WHERE policy_id = ?", (_policy_id(db, group),)
    ):
        _retire(db, member, reason)


def expose_totals(db: sqlite3.Connection, groups: set[int]) -> None:
    """Protect inputs counted in a summary without claiming anyone opened their runs."""
    for (group,) in db.execute(
        """UPDATE input_groups SET exposed=1 WHERE NOT exposed AND policy_id IN (
               SELECT policy_id FROM input_groups WHERE id IN (SELECT value FROM json_each(?))
           ) RETURNING id""",
        (canonical([*groups]),),
    ):
        record_event(db, group, "exposure", "comparison totals")


def expose(
    db: sqlite3.Connection,
    group: int,
    item: int,
    revision: int,
    *,
    choices_shown: bool = True,
    context_incomplete: bool = False,
    purpose: str = "development",
) -> None:
    db.execute("UPDATE input_groups SET exposed = 1 WHERE policy_id = ?", (_policy_id(db, group),))
    record_event(db, group, "exposure", purpose, revision, item)
    event = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    if not choices_shown or context_incomplete:
        db.execute(
            "INSERT INTO exposure_context VALUES (?,?,0,?,NULL)",
            (event, revision, context_incomplete),
        )
        return
    db.execute(
        """INSERT INTO exposure_context VALUES (?,?,0,0,
               (SELECT id FROM current_input_reviews WHERE group_id=?))""",
        (event, revision, group),
    )
    db.execute(
        """INSERT INTO shown_matches SELECT ?,id FROM current_matches
           WHERE left_id=? OR right_id=?""",
        (event, item, item),
    )
    db.execute(
        """INSERT INTO shown_resolutions SELECT ?,item_id,revision,field
           FROM current_resolutions WHERE item_id=?""",
        (event, item),
    )


def record_event(
    db: sqlite3.Connection,
    group: int,
    kind: str,
    detail: str,
    batch: int | None = None,
    item: int | None = None,
) -> None:
    db.execute(
        "INSERT INTO group_events(group_id, batch_id, item_id, kind, detail) VALUES (?,?,?,?,?)",
        (group, batch, item, kind, detail),
    )
