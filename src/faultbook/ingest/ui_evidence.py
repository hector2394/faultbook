import re
import sqlite3
from dataclasses import dataclass
from uuid import uuid4

from faultbook.ingest.records import Json

_KEY = re.compile(r"[a-f0-9]{32}")


class EvidenceUnavailable(LookupError):
    """The local browser cannot display this item or source version."""


@dataclass(frozen=True)
class EvidenceItem:
    id: int
    key: str
    group: int
    revision: int
    source: str
    execution: str | None


def withheld_step_decision(field: tuple[Json, ...]) -> bool:
    # Status and outcome jointly determine tool result badges.
    return len(field) == 3 and field[0] == "steps" and field[2] in ("outcome", "status")


def development_keys(db: sqlite3.Connection) -> tuple[str, ...]:
    rows = db.execute(
        """SELECT k.key FROM ui_item_keys k JOIN items i ON i.id=k.item_id
           JOIN input_groups g ON g.id=i.group_id WHERE g.split='development' ORDER BY i.id"""
    )
    return tuple(key for (key,) in rows)


def visible_item(db: sqlite3.Connection, key: str) -> EvidenceItem:
    if _KEY.fullmatch(key) is None:
        raise EvidenceUnavailable
    row = db.execute(
        """SELECT i.id,k.key,i.group_id,i.revision,substr(i.source,1,512),
                  CASE WHEN length(CAST(i.execution_id AS BLOB))<=4096 THEN i.execution_id END
           FROM ui_item_keys k JOIN item_state i ON i.id=k.item_id
           WHERE k.key=? AND i.split='development'""",
        (key,),
    ).fetchone()
    if row is None:
        raise EvidenceUnavailable
    return EvidenceItem(*row)


def item_key(db: sqlite3.Connection, item: int) -> str:
    row = db.execute("SELECT key FROM ui_item_keys WHERE item_id=?", (item,)).fetchone()
    if row is None or _KEY.fullmatch(row[0]) is None:
        raise EvidenceUnavailable
    return row[0]


def history_key(db: sqlite3.Connection, item: int, provenance: int) -> str:
    db.execute(
        """INSERT INTO ui_history_keys VALUES (?,?,?)
           ON CONFLICT(item_id,provenance_id) DO NOTHING""",
        (item, provenance, uuid4().hex),
    )
    key = db.execute(
        "SELECT key FROM ui_history_keys WHERE item_id=? AND provenance_id=?",
        (item, provenance),
    ).fetchone()[0]
    if _KEY.fullmatch(key) is None:
        raise EvidenceUnavailable
    return key


def history_provenance(db: sqlite3.Connection, item: int, key: str) -> int:
    if _KEY.fullmatch(key) is None:
        raise EvidenceUnavailable
    row = db.execute(
        "SELECT provenance_id FROM ui_history_keys WHERE key=? AND item_id=?", (key, item)
    ).fetchone()
    if row is None:
        raise EvidenceUnavailable
    return row[0]
