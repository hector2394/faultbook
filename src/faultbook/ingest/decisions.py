"""Preserve reviewer choices separately from imported evidence."""

import sqlite3
from dataclasses import dataclass

from faultbook.ingest.evidence import Fact


@dataclass(frozen=True)
class Resolution:
    revision: int
    fact: Fact
    reason: str
    current: bool


@dataclass(frozen=True)
class Exposure:
    recorded_revision: int
    revision: int
    legacy: bool
    uncertain: bool
    decisions: tuple[tuple[int, str], ...]
    matches: tuple[int, ...]
    input_review: int | None = None


def development_revision(db: sqlite3.Connection, item: int) -> tuple[int, int]:
    row = db.execute(
        "SELECT group_id, revision FROM item_state WHERE id = ? AND split = 'development'",
        (item,),
    ).fetchone()
    if row is None:
        raise LookupError("Item unavailable")
    return row[0], row[1]


def resolve(db: sqlite3.Connection, item: int, revision: int, selected: Fact, reason: str) -> None:
    result = db.execute(
        """INSERT INTO resolutions(item_id, revision, field, fact_id, reason)
           SELECT item_id, ?, field, id, ? FROM effective_facts
           JOIN unresolved_fields USING (item_id, field)
           WHERE item_id = ? AND field = ? AND value = ? AND first_batch = ?""",
        (revision, reason, item, *selected.key, selected.first_batch),
    )
    if result.rowcount != 1:
        raise ValueError("Expected an unresolved conflicting observation")


def history(db: sqlite3.Connection, item: int, facts: tuple[Fact, ...]) -> tuple[Resolution, ...]:
    rows = db.execute(
        """SELECT r.revision, f.field, f.value, r.reason, c.fact_id IS NOT NULL
           FROM resolutions r JOIN facts f ON f.id = r.fact_id
           LEFT JOIN current_resolutions c USING(item_id,revision,field)
           WHERE r.item_id = ? ORDER BY r.revision,r.field""",
        (item,),
    ).fetchall()
    if not rows:
        return ()
    by_field_and_value = {f.key: f for f in facts}
    return tuple(
        Resolution(rev, by_field_and_value[field, value], reason, bool(active))
        for rev, field, value, reason, active in rows
    )


def exposures(db: sqlite3.Connection, item: int) -> tuple[Exposure, ...]:
    development_revision(db, item)
    rows = db.execute(
        """SELECT c.event_id,e.batch_id,c.revision,c.legacy,c.uncertain,c.input_review
           FROM exposure_context c JOIN group_events e ON e.id=c.event_id
           WHERE e.item_id=? ORDER BY e.id""",
        (item,),
    )
    return tuple(_exposure(db, *row) for row in rows)


def _exposure(
    db: sqlite3.Connection,
    event: int,
    recorded: int,
    revision: int,
    legacy: bool,
    uncertain: bool,
    input_review: int | None,
) -> Exposure:
    choices = db.execute(
        "SELECT revision,field FROM shown_resolutions WHERE event_id=? ORDER BY field", (event,)
    )
    matches = db.execute(
        "SELECT match_id FROM shown_matches WHERE event_id=? ORDER BY match_id", (event,)
    )
    return Exposure(
        recorded,
        revision,
        bool(legacy),
        bool(uncertain),
        tuple(choices),
        tuple(m[0] for m in matches),
        input_review,
    )
