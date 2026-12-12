"""Check confirmed replay components against the current export locations."""

import sqlite3
from collections import defaultdict
from collections.abc import Iterator


def _links(db: sqlite3.Connection, group: int | None) -> Iterator[tuple[int, int]]:
    query = "SELECT left_id,right_id FROM current_matches WHERE decision='replay'"
    if group is None:
        yield from db.execute(query)
    else:
        yield from db.execute(
            query
            + """ AND left_id IN (
            SELECT i.id FROM items i JOIN input_groups g ON i.group_id=g.id
            WHERE g.policy_id=(SELECT policy_id FROM input_groups WHERE id=?))""",
            (group,),
        )


def components(db: sqlite3.Connection, group: int | None = None) -> Iterator[set[int]]:
    edges: dict[int, set[int]] = defaultdict(set)
    for left, right in _links(db, group):
        edges[left].add(right)
        edges[right].add(left)
    for seed in tuple(edges):
        if seed not in edges:
            continue
        pending = [seed]
        members: set[int] = set()
        while pending:
            item = pending.pop()
            if item not in members:
                members.add(item)
                pending.extend(edges.pop(item))
        yield members


def _locations(db: sqlite3.Connection, item: int) -> Iterator[tuple[int, str, int, bool]]:
    yield from db.execute(
        """SELECT b.id,b.file_fingerprint,f.line,b.line_delimited
        FROM fragments f JOIN batches b ON b.id=f.batch_id WHERE f.item_id=?""",
        (item,),
    )


def independent(db: sqlite3.Connection, members: set[int]) -> bool:
    batches: dict[int, int] = {}
    lines: dict[str, set[int]] = defaultdict(set)
    owners: dict[str, set[int]] = defaultdict(set)
    for item in members:
        for batch, digest, line, scoped in _locations(db, item):
            if batches.setdefault(batch, item) != item:
                return True
            if scoped:
                lines[digest].add(line)
                owners[digest].add(item)
                if len(lines[digest]) > 1 and len(owners[digest]) > 1:
                    return True
    return False


def validate(db: sqlite3.Connection, group: int, left: int, right: int) -> None:
    for members in components(db, group):
        if left not in members or right not in members:
            continue
        if independent(db, members):
            raise ValueError("Independent observations cannot be replays")
        for item in members:
            rows = db.execute(
                """SELECT right_id FROM current_matches
                WHERE decision='separate' AND left_id=?""",
                (item,),
            )
            if any(peer in members for (peer,) in rows):
                raise ValueError("Contradictory execution decisions")


def withdraw_invalid(db: sqlite3.Connection, batch: int | None = None) -> None:
    if not db.execute("SELECT 1 FROM match_decisions LIMIT 1").fetchone():
        return
    if batch is None:
        _withdraw(db, None)
        return
    groups = db.execute(
        """SELECT min(g.id) FROM fragments f JOIN items i ON i.id=f.item_id
        JOIN input_groups g ON g.id=i.group_id WHERE f.batch_id=? AND g.ambiguous
        GROUP BY g.policy_id""",
        (batch,),
    )
    for (group,) in groups:
        _withdraw(db, group)


def _withdraw(db: sqlite3.Connection, group: int | None) -> None:
    for members in components(db, group):
        if independent(db, members):
            db.executemany(
                """UPDATE match_decisions SET withdrawn=1
                WHERE id IN (SELECT id FROM current_matches
                             WHERE left_id=? AND decision='replay')""",
                ((item,) for item in members),
            )
