import hashlib
import os
import stat
from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from io import BufferedReader
from pathlib import Path
from typing import IO

from faultbook._workspace import NON_OWNER_ACCESS, check_access_list, ensure_workspace
from faultbook.ingest.errors import ImportRejected

COPY_BUFFER_BYTES = 1024 * 1024


def import_source(path: Path) -> AbstractContextManager[BufferedReader]:
    return _regular_file(ensure_workspace(path.parent) / path.name)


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
def snapshot_file(
    source: IO[bytes], raw: Path, *, limit: int | None = None
) -> Generator[tuple[Path, str]]:
    if limit is not None and os.fstat(source.fileno()).st_size > limit:
        raise ImportRejected("Submission too large")
    with pending_file(source, raw) as pending:
        descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            digest = _copy(source, stream, limit)
            os.fchmod(descriptor, 0o400)
        yield pending, digest


@contextmanager
def pending_file(source: IO[bytes], raw: Path) -> Generator[Path]:
    # The next writer can reclaim this name after an interrupted publication.
    pending = raw / ".faultbook-pending"
    if pending.is_symlink() or (
        pending.exists() and os.path.samestat(pending.stat(), os.fstat(source.fileno()))
    ):
        raise ImportRejected("Invalid staging path")
    pending.unlink(missing_ok=True)
    try:
        yield pending
    finally:
        pending.unlink(missing_ok=True)


def _copy(source: IO[bytes], stream: IO[bytes], limit: int | None) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(COPY_BUFFER_BYTES):
        if limit is not None and stream.tell() + len(chunk) > limit:
            raise ImportRejected("Submission too large")
        stream.write(chunk)
        digest.update(chunk)
    stream.flush()
    os.fsync(stream.fileno())
    return digest.hexdigest()


def publish(snapshot: Path, target: Path) -> None:
    # Publish only complete bytes. A retry can reuse a link left before SQLite committed.
    _verify(snapshot, target.name)
    try:
        target.hardlink_to(snapshot)
    except FileExistsError:
        _verify(target, target.name)


def sync_directory(directory: Path) -> None:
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
