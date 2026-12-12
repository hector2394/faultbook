import os
import sqlite3
import stat
from collections.abc import Generator
from contextlib import closing, contextmanager
from importlib.resources import files
from pathlib import Path

from faultbook.ingest.remapping import remap_groups_v3

MIGRATIONS = (
    "001_evidence.sql",
    "002_history.sql",
    "003_protection.sql",
    "004_line_scope.sql",
    "005_partial_errors.sql",
)


def prepare_project(name: str, home: Path) -> Path:
    if name in ("", ".", "..") or "/" in name or "\\" in name:
        raise ValueError("Expected a single project name")
    home = _check_workspace(home.absolute(), create=True)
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
    with transaction(database) as db:
        _migrate(db)
    return directory


def _check_workspace(home: Path, *, create: bool = False) -> Path:
    # Validate from the root so another account cannot replace a checked child.
    for folder in (*reversed(home.parents), home):
        try:
            info = folder.lstat()
        except FileNotFoundError:
            if not create:
                raise
            folder.mkdir(mode=0o700, exist_ok=True)
            info = folder.lstat()
        if create and stat.S_ISLNK(info.st_mode) and info.st_uid == 0:
            target = folder.resolve(strict=True) / home.relative_to(folder)
            return _check_workspace(target, create=True)
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid not in (0, os.getuid())
            or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)
        ):
            raise ValueError("Expected a workspace protected from other writers")
    return home


def _check_private(path: Path, *, directory: bool = False) -> None:
    info = path.lstat()
    valid_type = (
        stat.S_ISDIR(info.st_mode)
        if directory
        else (stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    )
    if not valid_type or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Expected private project storage")


@contextmanager
def transaction(database: Path) -> Generator[sqlite3.Connection]:
    _check_workspace(database.parent.parent)
    _check_private(database.parent, directory=True)
    _check_private(database.parent / "raw", directory=True)
    _check_private(database)
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.execute("COMMIT")


def _migrate(db: sqlite3.Connection) -> None:
    version: int = db.execute("PRAGMA user_version").fetchone()[0]
    if not 0 <= version <= len(MIGRATIONS):
        raise ValueError("Unsupported database version")
    folder = files("faultbook.ingest").joinpath("migrations")
    for number, name in enumerate(MIGRATIONS[version:], version + 1):
        db.executescript(folder.joinpath(name).read_text(encoding="utf-8"))
        if number == 3:
            _backfill_v3(db)
        db.execute(f"PRAGMA user_version = {number}")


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
