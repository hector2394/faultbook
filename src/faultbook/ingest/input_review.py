"""Review disagreement across executions without editing their original inputs."""

import json
import sqlite3
from dataclasses import dataclass

from faultbook.ingest.evidence import Fact
from faultbook.ingest.matches import Observation
from faultbook.ingest.records import Json


@dataclass(frozen=True)
class Choice:
    id: int
    value: Json
    reason: str
    current: bool


def history(db: sqlite3.Connection, group: int) -> tuple[Choice, ...]:
    rows = db.execute(
        """SELECT r.id,f.value,r.reason,c.id IS NOT NULL
        FROM input_reviews r JOIN facts f ON r.selected=f.id
        JOIN items i ON i.id=f.item_id LEFT JOIN current_input_reviews c ON c.id=r.id
        WHERE i.group_id=? ORDER BY r.id""",
        (group,),
    )
    return tuple(
        Choice(key, json.loads(value), reason, bool(current))
        for key, value, reason, current in rows
    )


def _require_group(db: sqlite3.Connection, group: int, observed: tuple[Observation, ...]) -> None:
    rows = db.execute(
        """SELECT id,revision FROM item_state WHERE group_id=?
        AND split='development' ORDER BY id""",
        (group,),
    )
    if tuple(rows) != observed or len(observed) < 2:
        raise ValueError("Expected all current runs for one input")
    if not db.execute(
        """SELECT 1 FROM disputed_inputs WHERE group_id=? AND
        (SELECT count(DISTINCT value) FROM active_inputs WHERE group_id=?
        AND field='["input_id"]')=1 AND NOT EXISTS (
        SELECT 1 FROM unresolved_fields u JOIN items i ON i.id=u.item_id
        WHERE i.group_id=? AND u.field IN ('["input"]','["input_id"]'))""",
        (group, group, group),
    ).fetchone():
        raise ValueError("Expected conflicting inputs across runs with one stable ID")


def choose(
    db: sqlite3.Connection,
    group: int,
    observed: tuple[Observation, ...],
    selected: Fact,
    reason: str,
) -> None:
    _require_group(db, group, observed)
    if type(reason) is not str or not reason.strip() or selected.field != ("input",):
        raise ValueError("Expected an input and a reason")
    row = db.execute(
        """INSERT INTO input_reviews(group_id,selected,reason)
        SELECT group_id,id,? FROM active_inputs WHERE group_id=? AND field=? AND value=?
        AND first_batch=? ORDER BY id LIMIT 1 RETURNING id""",
        (reason, group, *selected.key, selected.first_batch),
    ).fetchone()
    if not row:
        raise ValueError("Expected an observed input")
    db.execute(
        """INSERT INTO reviewed_inputs SELECT ?,id FROM active_inputs
        WHERE group_id=?""",
        (row[0], group),
    )
