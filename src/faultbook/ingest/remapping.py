"""Version 3 remap matching. Keep these rules fixed for upgrades from version 2."""

import sqlite3
from collections import defaultdict
from collections.abc import Iterator

type Fragment = tuple[int, str, int]
type Locations = dict[Fragment, int]
type Anchor = tuple[int, str]


def remap_groups_v3(db: sqlite3.Connection, batch: int) -> Iterator[set[int]]:
    prior = db.execute(
        """SELECT old.id FROM batches old JOIN batches current
           ON old.source = current.source AND old.file_fingerprint = current.file_fingerprint
           WHERE current.id = ? AND old.id < current.id""",
        (batch,),
    )
    for (previous,) in prior:
        before = _locations(db, previous)
        after = _locations(db, batch)
        changed = before.keys() ^ after.keys()
        if not changed:
            continue
        locations = before | after
        # A local child match cannot rule out a reserved parent on another line.
        placed = _relatives(set(before), after) | _relatives(set(after), before)
        if not changed <= placed:
            if len({item for _, _, item in locations}) > 1:
                yield set(locations.values())
            continue
        for branch in _branches(_relatives(changed, locations)):
            if len({item for _, _, item in branch}) > 1:
                yield {locations[key] for key in branch}


def _branches(related: set[Fragment]) -> Iterator[set[Fragment]]:
    paths = {_anchor(line, path) for line, path, _ in related}
    branches: dict[Anchor, set[Fragment]] = defaultdict(set)
    for key in related:
        for parent in _ancestors(key[0], key[1]):
            if parent in paths:
                branches[parent].add(key)
    yield from branches.values()


def _locations(db: sqlite3.Connection, batch: int) -> Locations:
    return {
        (line, pointer, item): group
        for line, pointer, item, group in db.execute(
            """SELECT f.line, f.pointer, i.id, i.group_id FROM fragments f
               JOIN items i ON i.id = f.item_id WHERE f.batch_id = ?""",
            (batch,),
        )
    }


def _relatives(changes: set[Fragment], locations: Locations) -> set[Fragment]:
    paths = {_anchor(line, path) for line, path, _ in changes}
    parents = {parent for line, path, _ in changes for parent in _ancestors(line, path)}
    return {
        key
        for key in locations
        if _anchor(key[0], key[1]) in parents
        or any(parent in paths for parent in _ancestors(key[0], key[1]))
    }


def _anchor(line: int, path: str) -> Anchor:
    # A bare line has no path to match against other lines in the file.
    return (0 if path else line, path)


def _ancestors(line: int, path: str) -> Iterator[Anchor]:
    while path:
        yield _anchor(line, path)
        path = path.rpartition("/")[0]
    yield _anchor(line, "")
