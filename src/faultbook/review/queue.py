import sqlite3
from random import SystemRandom

from faultbook.ingest.database import UiDatabase

_NEW = """
    SELECT i.group_id,i.id,coalesce(json_extract(b.selection,'$.method'),
                                   json_extract(b.selection,'$'))
    FROM item_state i JOIN batches b ON b.id=i.created
    WHERE i.split='development' AND NOT i.retired
      AND NOT EXISTS (SELECT 1 FROM review_queue q WHERE q.item_id=i.id)
    ORDER BY i.id
"""


def enqueue_new(database: UiDatabase) -> None:
    """Lock the project only when an import added executions."""
    with database.read_connection() as db:
        if db.execute(_NEW).fetchone() is None:
            return
    with database.transaction() as db:
        enqueue(db)


def enqueue(db: sqlite3.Connection) -> None:
    groups: dict[int, list[tuple[int, str]]] = {}
    for group, item, method in db.execute(_NEW).fetchall():
        route = method if method in ("challenge", "random") else "unknown"
        groups.setdefault(group, []).append((item, route))
    inputs = list(groups.values())
    SystemRandom().shuffle(inputs)
    for entries in inputs:
        db.executemany("INSERT INTO review_queue(item_id,selection) VALUES(?,?)", entries)
