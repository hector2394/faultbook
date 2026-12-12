import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from faultbook.ingest import policy, storage
from faultbook.ingest.config import resolve_default_home
from faultbook.ingest.database import prepare_project, transaction
from faultbook.ingest.evidence import Fact, read_facts
from faultbook.ingest.records import Batch, Identity


@dataclass(frozen=True)
class Item:
    id: int
    group_id: int
    source: str
    execution_id: Identity | None
    revision: int
    provisional: bool
    ambiguous: bool
    conflicting: bool
    retired: bool
    facts: tuple[Fact, ...]


class Project:
    def __init__(self, name: str, *, home: Path | None = None) -> None:
        if home is None:
            home = resolve_default_home()
        self.directory = prepare_project(name, home)
        self._database = self.directory / "faultbook.db"

    def import_file(self, batch: Batch, path: Path, read: storage.Reader) -> storage.Summary:
        return storage.import_file(self.directory, batch, path, read)

    def development_ids(self) -> tuple[int, ...]:
        with transaction(self._database) as db:
            rows = db.execute("SELECT id FROM item_state WHERE split = 'development' ORDER BY id")
            return tuple(item for (item,) in rows)

    def read(self, item: int) -> Item | None:
        with transaction(self._database) as db:
            row = db.execute(
                """SELECT group_id, source, execution_id, revision, provisional, ambiguous,
                          conflicting, retired FROM item_state
                   WHERE id = ? AND split = 'development'""",
                (item,),
            ).fetchone()
            if row is None:
                return None
            group, source, execution, revision, provisional, ambiguous, conflicting, retired = row
            policy.expose(db, group, item, revision)
            return Item(
                item,
                group,
                source,
                json.loads(execution) if execution is not None else None,
                revision,
                bool(provisional),
                bool(ambiguous),
                bool(conflicting),
                bool(retired),
                tuple(read_facts(db, item)),
            )

    def reserve(self, item: int, split: Literal["test", "audit"], reason: str) -> None:
        with transaction(self._database) as db:
            policy.reserve(db, _group(db, item), split, reason)

    def retire(self, item: int, reason: str) -> None:
        with transaction(self._database) as db:
            policy.retire(db, _group(db, item), reason)


def _group(db: sqlite3.Connection, item: int) -> int:
    row = db.execute("SELECT group_id FROM items WHERE id = ?", (item,)).fetchone()
    if row is None:
        raise LookupError("Item unavailable")
    return row[0]
