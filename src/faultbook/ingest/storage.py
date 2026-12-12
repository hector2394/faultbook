import hashlib
import os
import sqlite3
import stat
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import contextmanager
from io import BufferedReader
from pathlib import Path
from typing import IO

from faultbook._workspace import NON_OWNER_ACCESS, check_access_list, ensure_workspace
from faultbook.ingest import evidence, identity, policy
from faultbook.ingest.records import SPLITS, Batch, Record, canonical
from faultbook.ingest.remapping import remap_groups
from faultbook.ingest.summary import Summary, summarize

COPY_BUFFER_BYTES = 1024 * 1024

type Reader = Callable[[Path], Iterable[Record]]


class ImportRejected(ValueError):
    """Only structural diagnostics may cross the private import boundary."""


@contextmanager
def import_source(path: Path) -> Generator[BufferedReader]:
    try:
        with _regular_file(ensure_workspace(path.parent) / path.name) as source:
            yield source
    except ImportRejected:
        raise
    except (TypeError, ValueError, OverflowError, RecursionError, sqlite3.IntegrityError):
        raise ImportRejected("Invalid batch or record") from None
    except OSError:
        raise ImportRejected("Could not read or store the import") from None


def import_batch(
    db: sqlite3.Connection,
    raw: Path,
    source: BufferedReader,
    filename: str,
    batch: Batch,
    read: Reader,
) -> Summary:
    with _snapshot(source, raw) as (snapshot, digest):
        if batch.file_fingerprint is not None and batch.file_fingerprint != digest:
            raise ImportRejected("Unexpected file fingerprint")
        batch_id, replay = _batch(db, batch, filename, digest)
        if not replay:
            _ingest(db, batch_id, batch, digest, _records(read, snapshot))
        policy.record_import(db, batch_id, batch)
        summary = summarize(db, batch_id, replay=replay)
        _publish(snapshot, raw / digest)
    _sync_directory(raw)
    return summary


def _ingest(
    db: sqlite3.Connection, batch_id: int, batch: Batch, digest: str, rows: Iterator[Record]
) -> None:
    _stage(db, batch_id, batch.source, digest, rows)
    for groups in remap_groups(db, batch_id, line_delimited=batch.line_delimited):
        policy.protect_matches(db, groups)
    identity.flag_anonymous_matches(db, batch_id)


@contextmanager
def _regular_file(path: Path) -> Generator[BufferedReader]:
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ImportRejected("Expected a regular file")
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with open(os.open(path, flags), "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ImportRejected("Expected a regular file")
        yield source


@contextmanager
def _snapshot(source: IO[bytes], raw: Path) -> Generator[tuple[Path, str]]:
    # Only the writer owns this scratch name, including after a process exit.
    pending = raw / ".faultbook-pending"
    if pending.is_symlink() or (
        pending.exists() and os.path.samestat(pending.stat(), os.fstat(source.fileno()))
    ):
        raise ImportRejected("Invalid staging path")
    pending.unlink(missing_ok=True)
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            digest = _copy(source, stream)
            os.fchmod(descriptor, 0o400)
        yield pending, digest
    finally:
        pending.unlink(missing_ok=True)


def _copy(source: IO[bytes], stream: IO[bytes]) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(COPY_BUFFER_BYTES):
        stream.write(chunk)
        digest.update(chunk)
    stream.flush()
    os.fsync(stream.fileno())
    return digest.hexdigest()


def _publish(snapshot: Path, target: Path) -> None:
    # Publish only complete bytes. A retry can reuse a link left before SQLite committed.
    _verify(snapshot, target.name)
    try:
        target.hardlink_to(snapshot)
    except FileExistsError:
        _verify(target, target.name)


def _sync_directory(directory: Path) -> None:
    # Persist the published name before committing rows that rely on it.
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _verify(path: Path, digest: str) -> None:
    if path.is_symlink():
        raise ImportRejected("Invalid raw storage entry")
    check_access_list(path)
    with _regular_file(path) as stream:
        info = os.fstat(stream.fileno())
        if (
            info.st_nlink != 1
            or info.st_uid != os.getuid()
            or info.st_mode & NON_OWNER_ACCESS
            or hashlib.file_digest(stream, "sha256").hexdigest() != digest
        ):
            raise ImportRejected("Stored copy failed verification")


def _validate_batch(batch: Batch) -> None:
    if any(type(value) is not str or not value.strip() for value in (batch.source, batch.adapter)):
        raise ImportRejected("Missing source or adapter")
    if type(batch.versions) is not dict or (
        batch.origin is not None and type(batch.origin) is not str
    ):
        raise ImportRejected("Invalid provenance")
    if batch.split not in SPLITS:
        raise ImportRejected("Invalid split")


def _batch(db: sqlite3.Connection, batch: Batch, filename: str, digest: str) -> tuple[int, bool]:
    _validate_batch(batch)
    existing = db.execute(
        """SELECT id FROM batches WHERE source = ? AND file_fingerprint = ?
           AND mapping_fingerprint = ?""",
        (batch.source, digest, batch.mapping_fingerprint),
    ).fetchone()
    if existing:
        return existing[0], True
    return _insert_batch(db, batch, filename, digest), False


def _insert_batch(db: sqlite3.Connection, batch: Batch, filename: str, digest: str) -> int:
    batch_id: int = db.execute(
        """INSERT INTO batches(source, filename, file_fingerprint, adapter, mapping,
           mapping_fingerprint, origin, versions, selection, split, line_delimited)
           VALUES (?,?,?,?,?,?,?,?,?,?,?) RETURNING id""",
        (
            batch.source,
            filename,
            digest,
            batch.adapter,
            canonical(batch.mapping),
            batch.mapping_fingerprint,
            batch.origin,
            canonical(batch.versions),
            canonical(batch.selection),
            batch.split,
            batch.line_delimited,
        ),
    ).fetchone()[0]
    return batch_id


def _records(read: Reader, snapshot: Path) -> Iterator[Record]:
    try:
        yield from read(snapshot)
    except Exception:
        # A parser exception can contain protected keys, values or identifiers.
        raise ImportRejected("Reader rejected the import") from None


def _stage(
    db: sqlite3.Connection, batch: int, source: str, digest: str, rows: Iterator[Record]
) -> None:
    count = 0
    for row in rows:
        evidence.validate(row)
        item = identity.identify(db, source, digest, row)
        evidence.stage(db, batch, item, row, digest)
        count += 1
    if not count:
        raise ImportRejected("Empty batch")
    evidence.validate_batch(db, batch)
