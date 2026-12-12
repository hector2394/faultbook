"""Review possible executions without deleting or combining evidence."""

import sqlite3
from dataclasses import dataclass

from faultbook.ingest import policy
from faultbook.ingest.decisions import development_revision


@dataclass(frozen=True)
class Match:
    id: int
    left_id: int
    right_id: int
    left_revision: int
    right_revision: int
    decision: str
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
    first: tuple[int, int],
    second: tuple[int, int],
    decision: str,
    reason: str,
) -> None:
    (left, left_revision), (right, right_revision) = sorted((first, second))
    a, rev_a = development_revision(db, left)
    b, rev_b = development_revision(db, right)
    if (rev_a, rev_b) != (left_revision, right_revision):
        raise ValueError("Evidence has changed")
    if type(reason) is not str or decision not in ("replay", "separate") or not reason.strip():
        raise ValueError("Expected a match decision and a reason")
    _validate_pair(db, left, right)
    db.execute(
        """INSERT INTO match_decisions
           (left_id,right_id,left_revision,right_revision,decision,reason)
           VALUES(?,?,?,?,?,?)""",
        (left, right, rev_a, rev_b, decision, reason),
    )
    _components(db, a)
    policy.expose(db, a, left, rev_a)
    policy.expose(db, b, right, rev_b)


def _validate_pair(db: sqlite3.Connection, left: int, right: int) -> None:
    if not db.execute(
        "SELECT 1 FROM possible_matches WHERE candidate=? AND other=?", (left, right)
    ).fetchone():
        raise ValueError("Expected two possible matches from the same source")
    if db.execute(
        "SELECT 1 FROM current_matches WHERE left_id=? AND right_id=?", (left, right)
    ).fetchone():
        raise ValueError("Already confirmed")


def _components(db: sqlite3.Connection, group: int | None = None) -> dict[int, int]:
    rows = db.execute(
        """SELECT m.left_id,m.right_id,m.decision FROM current_matches m
           JOIN items i ON i.id=m.left_id JOIN input_groups g ON g.id=i.group_id
           WHERE ? IS NULL OR g.policy_id=(SELECT policy_id FROM input_groups WHERE id=?)""",
        (group, group),
    ).fetchall()
    roots: dict[int, int] = {}

    def root(item: int) -> int:
        while item in roots:
            item = roots[item]
        return item

    for left, right, decision in rows:
        if decision == "replay":
            a, b = root(left), root(right)
            if a != b:
                roots[max(a, b)] = min(a, b)
    if any(root(a) == root(b) for a, b, d in rows if d == "separate"):
        raise ValueError("Contradictory execution decisions")
    return {i: root(i) for i in roots}


def execution_groups(db: sqlite3.Connection) -> tuple[tuple[int, ...], ...]:
    roots = _components(db)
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
