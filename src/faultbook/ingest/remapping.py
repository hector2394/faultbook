"""Compare remapped fragments within the scope guaranteed by both readers."""

import sqlite3
from collections import defaultdict
from collections.abc import Collection, Iterator
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Fragment:
    line: int
    pointer: str
    item_id: int


type Locations = dict[Fragment, int]
type Anchor = tuple[int, str]


def remap_groups(db: sqlite3.Connection, batch: int, *, line_delimited: bool) -> Iterator[set[int]]:
    if not line_delimited:
        yield from remap_groups_v3(db, batch)
        return
    by_line = None
    for previous, before, after in _pairs_v3(db, batch):
        prior = db.execute("SELECT line_delimited FROM batches WHERE id = ?", (previous,))
        if not prior.fetchone()[0]:
            yield from _match_v3(before, after)
            continue
        if by_line is None:
            by_line = _by_line(after)
        for line, old in _by_line(before).items():
            if line in by_line:
                yield from _match_v3(old, by_line[line])


def remap_groups_v3(db: sqlite3.Connection, batch: int) -> Iterator[set[int]]:
    # Keep these whole-file rules fixed for the version 3 backfill.
    for _, before, after in _pairs_v3(db, batch):
        yield from _match_v3(before, after)


def _pairs_v3(db: sqlite3.Connection, batch: int) -> Iterator[tuple[int, Locations, Locations]]:
    prior = db.execute(
        """SELECT old.id FROM batches old JOIN batches current
           ON old.source = current.source AND old.file_fingerprint = current.file_fingerprint
           WHERE current.id = ? AND old.id < current.id""",
        (batch,),
    )
    after = None
    for (previous,) in prior:
        if after is None:
            after = _locations(db, batch)
        yield previous, _locations(db, previous), after


def _by_line(locations: Locations) -> dict[int, Locations]:
    lines: dict[int, Locations] = defaultdict(dict)
    for fragment, group in locations.items():
        lines[fragment.line][fragment] = group
    return lines


def _match_v3(before: Locations, after: Locations) -> Iterator[set[int]]:
    changed = before.keys() ^ after.keys()
    if not changed:
        return
    locations = before | after
    # A local child match cannot rule out a reserved parent on another line.
    placed = _relatives(set(before), after) | _relatives(set(after), before)
    if not changed <= placed:
        if _has_multiple_items(locations):
            yield set(locations.values())
        return
    for branch in _branches(_relatives(changed, locations)):
        if _has_multiple_items(branch):
            yield {locations[key] for key in branch}


def _has_multiple_items(fragments: Collection[Fragment]) -> bool:
    return len({fragment.item_id for fragment in fragments}) > 1


def _collect_anchors(fragments: set[Fragment]) -> set[Anchor]:
    return {_anchor(key.line, key.pointer) for key in fragments}


def _branches(related: set[Fragment]) -> Iterator[set[Fragment]]:
    paths = _collect_anchors(related)
    branches: dict[Anchor, set[Fragment]] = defaultdict(set)
    for key in related:
        for parent in _ancestors(key.line, key.pointer):
            if parent in paths:
                branches[parent].add(key)
    yield from branches.values()


def _locations(db: sqlite3.Connection, batch: int) -> Locations:
    return {
        Fragment(line, pointer, item): group
        for line, pointer, item, group in db.execute(
            """SELECT f.line, f.pointer, i.id, i.group_id FROM fragments f
               JOIN items i ON i.id = f.item_id WHERE f.batch_id = ?""",
            (batch,),
        )
    }


def _relatives(changes: set[Fragment], locations: Locations) -> set[Fragment]:
    paths = _collect_anchors(changes)
    parents = {parent for key in changes for parent in _ancestors(key.line, key.pointer)}
    return {
        key
        for key in locations
        if _anchor(key.line, key.pointer) in parents
        or any(parent in paths for parent in _ancestors(key.line, key.pointer))
    }


def _anchor(line: int, path: str) -> Anchor:
    # A bare line has no path to match against other lines in the file.
    return (0 if path else line, path)


def _ancestors(line: int, path: str) -> Iterator[Anchor]:
    while path:
        yield _anchor(line, path)
        path = path.rpartition("/")[0]
    yield _anchor(line, "")
