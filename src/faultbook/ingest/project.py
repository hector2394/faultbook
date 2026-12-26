import json
import re
import sqlite3
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Literal

from faultbook.ingest import decisions, input_review, policy, storage, submissions
from faultbook.ingest import matches as identity_matches
from faultbook.ingest.config import resolve_default_home
from faultbook.ingest.database import UiDatabase, prepare_project, transaction
from faultbook.ingest.detail_budget import enforce_detail_budget
from faultbook.ingest.evidence import Fact, read_facts
from faultbook.ingest.records import Batch, Identity, Split
from faultbook.ingest.ui_jobs import ImportLedger, StageStamp

_VIEW_MAX_ROWS = 50_000
_VIEW_MAX_BYTES = 64 * 1024**2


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
    resolution_history: tuple[decisions.Resolution, ...] = ()
    match_history: tuple[identity_matches.Match, ...] = ()
    input_history: tuple[input_review.Choice, ...] = ()

    @property
    def observation(self) -> identity_matches.Observation:
        return identity_matches.Observation(self.id, self.revision)

    @property
    def matches(self) -> tuple[identity_matches.Match, ...]:
        return tuple(match for match in self.match_history if match.current)

    @property
    def resolutions(self) -> tuple[tuple[Fact, str], ...]:
        return tuple((r.fact, r.reason) for r in self.resolution_history if r.current)


class Project:
    def __init__(self, name: str, *, home: Path | None = None) -> None:
        self.directory = prepare_project(name, resolve_default_home() if home is None else home)
        self._database = self.directory / "faultbook.db"

    def start_import_ledger(self, staging: StageStamp) -> ImportLedger:
        return ImportLedger(self.ui_database, staging)

    def ui_scope(self) -> str:
        return self.ui_database.scope

    @cached_property
    def ui_database(self) -> UiDatabase:
        with transaction(self._database) as db:
            row = db.execute("SELECT scope FROM ui_scope WHERE singleton = 1").fetchone()
            scope: object = row[0] if row is not None else None
        if not isinstance(scope, str) or re.fullmatch(r"[a-f0-9]{32}", scope) is None:
            raise ValueError("Invalid local project identity")
        return UiDatabase(self._database, scope)

    def import_file(self, batch: Batch, path: Path, read: storage.Reader) -> storage.Summary:
        return self._import(batch, path, read, submission=False)

    def _import(
        self, batch: Batch, path: Path, read: storage.Reader, *, submission: bool
    ) -> storage.Summary:
        with storage.open_import(path) as source:
            if submission:
                return submissions.accept(self._database, source, path.name, batch, read)
            with transaction(self._database) as db:
                return storage.import_batch(
                    db, self.directory / "raw", source, path.name, batch, read
                )

    def submit_file(self, batch: Batch, path: Path, read: storage.Reader) -> None:
        """A trusted adapter may acknowledge submission without disclosing any counts."""
        try:
            self._import(batch, path, read, submission=True)
        except storage.ImportRejected:
            # Only the owner sees the outcome. The failed import has rolled back.
            with transaction(self._database) as db:
                db.execute("INSERT INTO submissions(accepted) VALUES(0)")

    def exposures(self, item: int) -> tuple[decisions.Exposure, ...]:
        with transaction(self._database) as db:
            return decisions.exposures(db, item)

    def confirm_match(
        self, first: Item, second: Item, decision: identity_matches.Decision, reason: str
    ) -> None:
        with transaction(self._database) as db:
            identity_matches.confirm(db, first.observation, second.observation, decision, reason)

    def execution_groups(self) -> tuple[tuple[int, ...], ...]:
        """Group confirmed development replays and omit pending matches."""
        with transaction(self._database) as db:
            return identity_matches.execution_groups(db)

    def development_ids(self) -> tuple[int, ...]:
        with transaction(self._database) as db:
            rows = db.execute("SELECT id FROM item_state WHERE split = 'development' ORDER BY id")
            return tuple(item for (item,) in rows)

    def read(self, item: int) -> Item | None:
        return self._read(item, bounded=False)

    def read_for_display(self, item: int) -> Item | None:
        return self._read(item, bounded=True)

    def _read(self, item: int, *, bounded: bool) -> Item | None:
        connection = self.ui_database.transaction() if bounded else transaction(self._database)
        with connection as db:
            return read_and_expose(db, item, bounded=bounded)

    def resolve(self, item: int, revision: int, selected: Fact, reason: str) -> None:
        """Choose a conflicting value at the revision the caller inspected."""
        if type(reason) is not str or not reason.strip() or type(revision) is not int:
            raise ValueError("Expected a revision and a reason")
        with transaction(self._database) as db:
            group, current = decisions.development_revision(db, item)
            if revision != current:
                raise ValueError("Evidence has changed")
            decisions.resolve(db, item, revision, selected, reason)
            policy.expose(db, group, item, revision)

    def resolve_input(self, items: tuple[Item, ...], selected: Fact, reason: str) -> None:
        """Choose the observed input for a stable ID across all inspected runs."""
        if not items:
            raise ValueError("Expected reviewed runs")
        with transaction(self._database) as db:
            group, _ = decisions.development_revision(db, items[0].id)
            for item in items:
                _check_review(db, group, item)
            observed = tuple(sorted(item.observation for item in items))
            input_review.choose(db, group, observed, selected, reason)
            for item in observed:
                policy.expose(db, group, *item)

    def reserve(self, item: int, split: Literal["test", "audit"], reason: str) -> None:
        with transaction(self._database) as db:
            policy.reserve(db, _group(db, item), split, reason)

    def retire(self, item: int, reason: str) -> None:
        with transaction(self._database) as db:
            policy.retire(db, _group(db, item), reason)


def read_and_expose(db: sqlite3.Connection, item: int, *, bounded: bool) -> Item | None:
    detail = read_development_item(db, item, bounded=bounded)
    if detail is not None:
        policy.expose(db, detail.group_id, item, detail.revision, context_incomplete=bounded)
    return detail


def read_development_item(db: sqlite3.Connection, item: int, *, bounded: bool) -> Item | None:
    """Read the evidence within the caller's project transaction."""
    return _read_split(db, item, "development", bounded=bounded)


def read_test_item(db: sqlite3.Connection, item: int) -> Item | None:
    """Read reserved evidence for a blind test, which records who has seen it."""
    return _read_split(db, item, "test", bounded=True)


def check_detail(db: sqlite3.Connection, item: int, split: Split) -> bool:
    """Check the split and size limit before reading evidence in this transaction."""
    row = db.execute(
        "SELECT group_id FROM item_state WHERE id = ? AND split = ?", (item, split)
    ).fetchone()
    if row is None:
        return False
    enforce_detail_budget(db, item, row[0], max_rows=_VIEW_MAX_ROWS, max_bytes=_VIEW_MAX_BYTES)
    return True


def _read_split(db: sqlite3.Connection, item: int, split: Split, *, bounded: bool) -> Item | None:
    if bounded and not check_detail(db, item, split):
        return None
    db.row_factory = sqlite3.Row
    row = db.execute(
        """SELECT group_id, source, execution_id, revision, provisional, needs_confirmation,
                  conflicting, retired FROM reviewed_items
           WHERE id = ? AND split = ?""",
        (item, split),
    ).fetchone()
    if row is None:
        return None
    return _read_item(db, item, row)


def _check_review(db: sqlite3.Connection, group: int, item: Item) -> None:
    if item.group_id != group or decisions.development_revision(db, item.id) != (
        group,
        item.revision,
    ):
        raise ValueError("Reviewed evidence has changed")
    # A decision can change the active evidence without a new import revision.
    rows = db.execute(
        """SELECT r.field,f.value FROM current_resolutions r
           JOIN facts f ON f.id=r.fact_id WHERE r.item_id=?""",
        (item.id,),
    )
    if set(rows) != {fact.key for fact, _ in item.resolutions}:
        raise ValueError("Reviewed choices have changed")
    if identity_matches.history(db, item.id) != item.match_history:
        raise ValueError("Reviewed matches have changed")


def _group(db: sqlite3.Connection, item: int) -> int:
    row = db.execute("SELECT group_id FROM items WHERE id = ?", (item,)).fetchone()
    if row is None:
        raise LookupError("Item unavailable")
    return row[0]


def _read_item(db: sqlite3.Connection, item: int, row: sqlite3.Row) -> Item:
    group, source, execution, revision, provisional, ambiguous, conflicting, retired = row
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
        decisions.history(db, item, facts),
        identity_matches.history(db, item),
        input_review.history(db, group),
    )
