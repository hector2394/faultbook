import os
import sqlite3
import stat
import sys
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, closing, contextmanager, suppress
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from time import sleep

from faultbook import _windows
from faultbook._workspace import (
    NON_OWNER_ACCESS,
    WorkspaceError,
    check_access_list,
    ensure_workspace,
)
from faultbook.ingest import input_protection, replays
from faultbook.ingest.remapping import remap_groups_v3

MIGRATIONS = (
    "001_evidence.sql",
    "002_history.sql",
    "003_protection.sql",
    "004_line_scope.sql",
    "005_partial_errors.sql",
    "006_resolutions.sql",
    "007_review_history.sql",
    "008_review_scope.sql",
    "009_input_review.sql",
    "010_input_protection.sql",
    "011_system_text.sql",
    "012_ui_scope.sql",
    "013_import_receipts.sql",
    "014_import_staging.sql",
    "015_import_staging_lease.sql",
    "016_ui_source_mappings.sql",
    "017_ui_mapping_reuse_receipt.sql",
    "018_ui_import_split.sql",
    "019_ui_evidence_refs.sql",
    "020_ui_mapping_issues.sql",
    "021_review.sql",
    "022_judges.sql",
    "023_item_reads.sql",
    "024_blind_tests.sql",
    "025_judge_problems.sql",
    "026_paired_blind_tests.sql",
    "027_regressions.sql",
    "028_external_verdicts.sql",
    "029_rule_reasons.sql",
    "030_images.sql",
)
_WRITE_ATTEMPTS = 3


class ProjectChanged(RuntimeError):
    """The database no longer belongs to the project opened by this UI."""


@dataclass(frozen=True)
class UiDatabase:
    path: Path
    scope: str

    @contextmanager
    def worker(self, *, interactive: bool = False) -> Generator["UiDatabase"]:
        """Keep prepared statements for one job, with a new transaction for each input."""
        identity = self.path.lstat()
        with _writer(self.path) as writer, read_connection(self.path) as reader:
            if not interactive:
                writer.execute("PRAGMA synchronous = NORMAL")
            yield _Worker(self.path, self.scope, identity, writer, reader)

    def _connection(
        self, *, write: bool, timeout: float = 5.0
    ) -> AbstractContextManager[sqlite3.Connection]:
        return _writer(self.path, timeout=timeout) if write else read_connection(self.path)

    @contextmanager
    def transaction(self, *, timeout: float = 5.0) -> Generator[sqlite3.Connection]:
        with self._connection(write=True, timeout=timeout) as db, _write(db):
            self._require_scope(db)
            yield db

    @contextmanager
    def read_connection(self) -> Generator[sqlite3.Connection]:
        with self._connection(write=False) as db:
            # Pin the identity check and the following reads to one SQLite snapshot.
            db.execute("BEGIN")
            self._require_scope(db)
            yield db

    def _require_scope(self, db: sqlite3.Connection) -> None:
        row = db.execute("SELECT scope FROM ui_scope WHERE singleton = 1").fetchone()
        if row is None or row[0] != self.scope:
            raise ProjectChanged("Local project changed")


@dataclass(frozen=True)
class _Worker(UiDatabase):
    identity: os.stat_result
    writer: sqlite3.Connection
    reader: sqlite3.Connection

    @contextmanager
    def _connection(self, *, write: bool, timeout: float = 5.0) -> Generator[sqlite3.Connection]:
        check_project(self.path)
        if not os.path.samestat(self.identity, self.path.lstat()):
            raise ProjectChanged("Local project changed")
        db = self.writer if write else self.reader
        db.row_factory = None
        if write:
            db.execute(f"PRAGMA busy_timeout = {int(timeout * 1000)}")
        try:
            yield db
        finally:
            # Release the read snapshot or roll back an interrupted write before the next input.
            if db.in_transaction:
                db.execute("ROLLBACK")


def prepare_project(name: str, home: Path) -> Path:
    if name in ("", ".", "..") or "/" in name or "\\" in name:
        raise ValueError("Expected a single project name")
    if sys.platform == "win32" and not _windows.valid_name(name):
        raise ValueError("Expected a valid Windows project name")
    home = ensure_workspace(home, create=True)
    directory = home / name
    raw = directory / "raw"
    database = directory / "faultbook.db"
    for folder in (directory, raw):
        folder.mkdir(mode=0o700, exist_ok=True)
        _check_private(folder, directory=True)
    try:
        database.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        _check_private(database)
    _check_sidecars(database)
    _enable_wal(database)
    with transaction(database) as db:
        _migrate(db)
    return directory


def _check_sidecars(database: Path) -> None:
    for suffix in ("-wal", "-shm"):
        path = database.with_name(f"{database.name}{suffix}")
        with suppress(FileNotFoundError):
            try:
                _check_private(path)
            except WorkspaceError:
                # The last connection can close between lstat and the access list lookup.
                path.lstat()
                raise


def _enable_wal(database: Path) -> None:
    for attempt in range(20):
        try:
            with closing(sqlite3.connect(database, autocommit=True, timeout=5.0)) as db:
                if db.execute("PRAGMA journal_mode").fetchone() == ("wal",):
                    return
                if db.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",):
                    return
        except sqlite3.OperationalError:
            if attempt == 19:
                raise
            sleep(0.02 * (attempt + 1))


def _check_private(path: Path, *, directory: bool = False) -> None:
    info = path.lstat()
    if info.st_nlink == 0:
        # SQLite unlinked a sidecar during lookup. Check whatever now owns the path.
        info = path.lstat()
    valid_type = (
        stat.S_ISDIR(info.st_mode)
        if directory
        else (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    )
    if not valid_type or (
        sys.platform != "win32" and (info.st_uid != os.getuid() or info.st_mode & NON_OWNER_ACCESS)
    ):
        raise ValueError("Expected private project storage")
    check_access_list(path)


def check_project(database: Path) -> None:
    ensure_workspace(database.parent.parent)
    _check_private(database.parent, directory=True)
    _check_private(database.parent / "raw", directory=True)
    _check_private(database)
    _check_sidecars(database)


@contextmanager
def _writer(database: Path, *, timeout: float = 5.0) -> Generator[sqlite3.Connection]:
    check_project(database)
    with closing(sqlite3.connect(database, autocommit=True, timeout=timeout)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA trusted_schema = OFF")
        # A concurrent reader can keep the WAL open after a reviewer saves.
        db.execute("PRAGMA synchronous = FULL")
        yield db


@contextmanager
def _write(db: sqlite3.Connection) -> Generator[None]:
    db.execute("BEGIN IMMEDIATE")
    yield
    db.execute("COMMIT")


@contextmanager
def transaction(database: Path, *, timeout: float = 5.0) -> Generator[sqlite3.Connection]:
    with _writer(database, timeout=timeout) as db, _write(db):
        yield db


def retry_write(write: Callable[[], None]) -> None:
    """Repeat a write that must not be lost while another process holds the database."""
    for attempt in range(_WRITE_ATTEMPTS):
        try:
            return write()
        except sqlite3.OperationalError:
            if attempt == _WRITE_ATTEMPTS - 1:
                raise
            sleep(0.05 * (attempt + 1))


@contextmanager
def read_connection(database: Path) -> Generator[sqlite3.Connection]:
    check_project(database)
    uri = database.absolute().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, autocommit=True)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("PRAGMA query_only = ON")
        yield db


def _migrate(db: sqlite3.Connection) -> None:
    version: int = db.execute("PRAGMA user_version").fetchone()[0]
    if not 0 <= version <= len(MIGRATIONS):
        raise ValueError("Unsupported database version")
    folder = files("faultbook.ingest").joinpath("migrations")
    for number, name in enumerate(MIGRATIONS[version:], version + 1):
        db.executescript(folder.joinpath(name).read_text(encoding="utf-8"))
        if number == 3:
            _backfill_v3(db)
        if number == 9:
            replays.withdraw_invalid(db)
        db.execute(f"PRAGMA user_version = {number}")
    input_protection.refresh_text_links(db)


def _backfill_v3(db: sqlite3.Connection) -> None:
    # Freeze historical reservations independently of future import policy.
    for (batch,) in db.execute("SELECT id FROM batches ORDER BY id"):
        for groups in remap_groups_v3(db, batch):
            lookup = "SELECT policy_id FROM input_groups WHERE id = ?"
            policies = {db.execute(lookup, (group,)).fetchone()[0] for group in groups}
            target = min(policies)
            db.executemany(
                "UPDATE input_groups SET ambiguous = 1 WHERE id = ?", ((g,) for g in groups)
            )
            db.executemany(
                "UPDATE input_groups SET policy_id = ? WHERE policy_id = ?",
                ((target, policy) for policy in policies - {target}),
            )

    db.executescript("""
        CREATE TEMP TABLE protected_v3 AS
        SELECT policy_id, max(exposed) AS exposed, max(retired) AS retired,
               CASE WHEN max(split = 'audit') THEN 'audit'
                    WHEN max(split = 'test') THEN 'test' ELSE 'development' END AS split
        FROM input_groups GROUP BY policy_id HAVING count(*) > 1;

        INSERT INTO group_events(group_id, kind, detail)
        SELECT g.id, p.split, 'linked input'
        FROM input_groups g JOIN protected_v3 p USING (policy_id) WHERE g.split != p.split;

        INSERT INTO group_events(group_id, kind, detail)
        SELECT g.id, 'retirement', 'development exposure'
        FROM input_groups g JOIN protected_v3 p USING (policy_id)
        WHERE p.split != 'development' AND p.exposed AND NOT p.retired;

        UPDATE input_groups SET split = p.split, exposed = p.exposed,
               retired = p.retired OR (p.exposed AND p.split != 'development')
        FROM protected_v3 p WHERE input_groups.policy_id = p.policy_id;
    """)
