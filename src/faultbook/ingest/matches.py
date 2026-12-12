"""Review possible executions without deleting or combining evidence."""

import sqlite3
from dataclasses import dataclass
from typing import Literal, NamedTuple

from faultbook.ingest import policy
from faultbook.ingest.decisions import development_revision

type Decision = Literal["replay", "separate"]


class Observation(NamedTuple):
    id: int
    revision: int


@dataclass(frozen=True)
class Match:
    id: int
    left_id: int
    right_id: int
    left_revision: int
    right_revision: int
    decision: Decision
    reason: str
    current: bool


def history(db: sqlite3.Connection, item: int) -> tuple[Match, ...]:
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute(
        """SELECT m.*, c.id IS NOT NULL AS current FROM match_decisions m
           LEFT JOIN current_matches c ON m.id=c.id
           WHERE m.left_id=? OR m.right_id=? ORDER BY m.id""",
        (item, item),
    )
    return tuple(
        Match(
            id=row["id"],
            left_id=row["left_id"],
            right_id=row["right_id"],
            left_revision=row["left_revision"],
            right_revision=row["right_revision"],
            decision=row["decision"],
            reason=row["reason"],
            current=bool(row["current"]),
        )
        for row in rows
    )


def confirm(
    db: sqlite3.Connection,
    first: Observation,
    second: Observation,
    decision: Decision,
    reason: str,
) -> None:
    left, right = sorted((first, second))
    left_group = _check_revision(db, left)
    right_group = _check_revision(db, right)
    if type(reason) is not str or decision not in ("replay", "separate") or not reason.strip():
        raise ValueError("Expected a match decision and a reason")
    _validate_pair(db, left.id, right.id)
    _record(db, left, right, decision, reason)
    policy.expose(db, left_group, *left)
    policy.expose(db, right_group, *right)


def _check_revision(db: sqlite3.Connection, observed: Observation) -> int:
    group, revision = development_revision(db, observed.id)
    if revision != observed.revision:
        raise ValueError("Evidence has changed")
    return group


def _record(
    db: sqlite3.Connection, left: Observation, right: Observation, decision: Decision, reason: str
) -> None:
    db.execute(
        """INSERT INTO match_decisions
           (left_id,right_id,left_revision,right_revision,decision,reason)
           VALUES(?,?,?,?,?,?)""",
        (left.id, right.id, left.revision, right.revision, decision, reason),
    )
    if db.execute(
        """SELECT 1 FROM replay_links l JOIN independent_rows r
           ON l.start=r.candidate AND l.peer=r.other LIMIT 1"""
    ).fetchone():
        raise ValueError("Independent observations cannot be replays")
    if db.execute(
        """SELECT 1 FROM current_matches m JOIN replay_links l
           ON l.start=m.left_id AND l.peer=m.right_id WHERE m.decision='separate' LIMIT 1"""
    ).fetchone():
        raise ValueError("Contradictory execution decisions")


def _validate_pair(db: sqlite3.Connection, left: int, right: int) -> None:
    if not db.execute(
        "SELECT 1 FROM possible_matches WHERE candidate=? AND other=?", (left, right)
    ).fetchone():
        raise ValueError("Expected two possible matches from the same source")
    if db.execute(
        "SELECT 1 FROM current_matches WHERE left_id=? AND right_id=?", (left, right)
    ).fetchone():
        raise ValueError("Already confirmed")


def execution_groups(db: sqlite3.Connection) -> tuple[tuple[int, ...], ...]:
    roots = dict(db.execute("SELECT start,min(peer) FROM replay_links GROUP BY start"))
    groups: dict[int, list[int]] = {}
    pending: set[int] = set()
    for item, ambiguous in db.execute(
        "SELECT id,needs_confirmation FROM reviewed_items WHERE split='development' ORDER BY id"
    ):
        root = roots.get(item, int(item))
        groups.setdefault(root, []).append(item)
        if ambiguous:
            pending.add(root)
    return tuple(tuple(items) for root, items in groups.items() if root not in pending)
