import hashlib
import os
import stat
import sys
from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from io import BufferedReader
from pathlib import Path
from typing import IO

from faultbook import _windows
from faultbook._workspace import (
    NON_OWNER_ACCESS,
    check_access_list,
    ensure_workspace,
)
from faultbook.ingest.errors import ImportRejected

COPY_BUFFER_BYTES = 1024 * 1024


if sys.platform == "win32":
    import msvcrt

    import win32con
    import win32file

    def open_windows_file(path: Path, *, writable: bool = False) -> int:
        # Open the entry itself, even if a link replaces it after lstat.
        access = win32con.GENERIC_READ
        if writable:
            access |= win32con.GENERIC_WRITE
        try:
            handle = win32file.CreateFile(
                str(path),
                access,
                win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
                None,
                win32con.OPEN_EXISTING,
                win32file.FILE_FLAG_OPEN_REPARSE_POINT,
                None,
            )
        except win32file.error:
            raise OSError("Cannot open a regular file") from None
        flags = os.O_BINARY | (os.O_RDWR if writable else os.O_RDONLY)
        descriptor = msvcrt.open_osfhandle(int(handle), flags)
        handle.Detach()
        return descriptor

    def _move_snapshot(snapshot: Path, target: Path) -> None:
        # A same-directory write-through move commits the name without replacing a prior copy.
        if os.path.lexists(target):
            raise FileExistsError
        try:
            win32file.MoveFileEx(  # pyright: ignore[reportUnknownMemberType]
                str(snapshot), str(target), win32file.MOVEFILE_WRITE_THROUGH
            )
        except win32file.error:
            raise OSError("Cannot store the import") from None


def import_source(path: Path) -> AbstractContextManager[BufferedReader]:
    if sys.platform == "win32" and not _windows.valid_name(path.name):
        raise ImportRejected("Expected a regular file")
    return _regular_file(ensure_workspace(path.parent) / path.name)


@contextmanager
def _regular_file(path: Path) -> Generator[BufferedReader]:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise ImportRejected("Expected a regular file")
    if sys.platform == "win32":
        if before.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ImportRejected("Expected a regular file")
        descriptor = open_windows_file(path)
    else:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with open(descriptor, "rb") as source:
        opened = os.fstat(source.fileno())
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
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
            if sys.platform != "win32":
                os.fchmod(descriptor, 0o400)
        if sys.platform == "win32":
            pending.chmod(stat.S_IREAD)
        yield pending, digest


@contextmanager
def pending_file(source: IO[bytes], raw: Path) -> Generator[Path]:
    # The next writer can reclaim this name after an interrupted publication.
    pending = raw / ".faultbook-pending"
    if pending.is_symlink() or (
        pending.exists() and os.path.samestat(pending.stat(), os.fstat(source.fileno()))
    ):
        raise ImportRejected("Invalid staging path")
    _discard_pending(pending)
    try:
        yield pending
    finally:
        _discard_pending(pending)


def _discard_pending(pending: Path) -> None:
    if sys.platform == "win32":
        try:
            info = pending.lstat()
        except FileNotFoundError:
            return
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ImportRejected("Invalid staging path")
        check_access_list(pending)
        pending.chmod(stat.S_IWRITE)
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
    # A retry can reuse a verified copy left before SQLite committed.
    _verify(snapshot, target.name)
    try:
        if sys.platform == "win32":
            _move_snapshot(snapshot, target)
        else:
            target.hardlink_to(snapshot)
    except FileExistsError:
        _verify(target, target.name)


def finish_publication(snapshot: Path) -> None:
    if sys.platform == "win32":
        _discard_pending(snapshot)
        return
    snapshot.unlink()
    # Persist the published name before committing rows that rely on it.
    descriptor = os.open(snapshot.parent, os.O_RDONLY | os.O_DIRECTORY)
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
            or (
                sys.platform != "win32"
                and (info.st_uid != os.getuid() or info.st_mode & NON_OWNER_ACCESS)
            )
            or hashlib.file_digest(stream, "sha256").hexdigest() != digest
        ):
            raise ImportRejected("Stored copy failed verification")
