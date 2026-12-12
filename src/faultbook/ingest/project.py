import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from faultbook.ingest import policy, raw, storage
from faultbook.ingest.config import resolve_default_home
from faultbook.ingest.database import prepare_project, transaction
from faultbook.ingest.evidence import Fact, read_facts
from faultbook.ingest.records import Batch, Identity, canonical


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
    resolutions: tuple[tuple[Fact, str], ...] = ()


class Project:
    def __init__(self, name: str, *, home: Path | None = None) -> None:
        self.directory = prepare_project(name, resolve_default_home() if home is None else home)
        self._database = self.directory / "faultbook.db"

    def import_file(self, batch: Batch, path: Path, read: storage.Reader) -> storage.Summary:
        try:
            with raw.import_source(path) as source, transaction(self._database) as db:
                return storage.import_batch(
                    db, self.directory / "raw", source, path.name, batch, read
                )
        except storage.ImportRejected:
            raise
        except (TypeError, ValueError, OverflowError, RecursionError, sqlite3.IntegrityError):
            raise storage.ImportRejected("Invalid batch or record") from None
        except OSError:
            raise storage.ImportRejected("Could not read or store the import") from None

    def submit_file(self, batch: Batch, path: Path, read: storage.Reader) -> None:
        """A trusted adapter may acknowledge submission without disclosing any counts."""
        self.import_file(batch, path, read)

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
            facts = tuple(read_facts(db, item))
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
                facts,
                _resolutions(db, item, revision, facts),
            )

    def resolve(self, item: int, revision: int, selected: Fact, reason: str) -> None:
        """Choose a conflicting value at the revision the caller inspected."""
        if type(reason) is not str or not reason.strip() or type(revision) is not int:
            raise ValueError("Expected a revision and a reason")
        with transaction(self._database) as db:
            group, current = _development_revision(db, item)
            if revision != current:
                raise ValueError("Evidence has changed")
            _record_resolution(db, item, revision, selected, reason)
            policy.expose(db, group, item, revision)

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


def _development_revision(db: sqlite3.Connection, item: int) -> tuple[int, int]:
    row = db.execute(
        "SELECT group_id, revision FROM item_state WHERE id = ? AND split = 'development'",
        (item,),
    ).fetchone()
    if row is None:
        raise LookupError("Item unavailable")
    return row[0], row[1]


def _record_resolution(
    db: sqlite3.Connection, item: int, revision: int, selected: Fact, reason: str
) -> None:
    result = db.execute(
        """INSERT INTO resolutions(item_id, revision, field, fact_id, reason)
           SELECT item_id, ?, field, id, ? FROM effective_facts
           JOIN unresolved_fields USING (item_id, field)
           WHERE item_id = ? AND field = ? AND value = ? AND first_batch = ?""",
        (
            revision,
            reason,
            item,
            canonical(list(selected.field)),
            canonical(selected.value),
            selected.first_batch,
        ),
    )
    if result.rowcount != 1:
        raise ValueError("Expected an unresolved conflicting observation")


def _resolutions(
    db: sqlite3.Connection, item: int, revision: int, facts: tuple[Fact, ...]
) -> tuple[tuple[Fact, str], ...]:
    choices = db.execute(
        """SELECT f.field, f.value, r.reason FROM resolutions r JOIN facts f ON f.id = r.fact_id
           WHERE r.item_id = ? AND r.revision = ? ORDER BY f.field""",
        (item, revision),
    ).fetchall()
    if not choices:
        return ()
    by_value = {(canonical(list(f.field)), canonical(f.value)): f for f in facts}
    return tuple((by_value[field, value], reason) for field, value, reason in choices)
