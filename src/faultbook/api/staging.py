import logging
import os
import re
import sqlite3
import stat
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from faultbook._workspace import WorkspaceError, check_access_list
from faultbook.api.jobs import MAX_STAGED_IMPORTS, Jobs
from faultbook.ingest.database import ProjectChanged
from faultbook.ingest.project import Project
from faultbook.ingest.ui_jobs import ImportLedger, StageStamp

if sys.platform == "win32":
    import msvcrt

    from faultbook.ingest.raw import open_windows_file
else:
    import fcntl

_logger = logging.getLogger(__name__)
_PREFIX = ".ui-imports-"
_LEASE = ".lease"
_STAGE_NAME = re.compile(r"\.ui-imports-[a-z0-9_]{8}")
_JOB_NAME = re.compile(r"[a-f0-9]{32}")


def _identity(info: os.stat_result) -> tuple[int, int]:
    # Windows volume and file IDs are unsigned. SQLite stores signed integers.
    def signed(value: int) -> int:
        if not 0 <= value < 2**64:
            raise WorkspaceError("Unsupported staging file identity")
        return value if value < 2**63 else value - 2**64

    return signed(info.st_dev), signed(info.st_ino)


@contextmanager
def stage_jobs(project: Project) -> Generator[Jobs]:
    ledger: ImportLedger | None = None
    stamp: StageStamp | None = None
    try:
        with TemporaryDirectory(prefix=_PREFIX, dir=project.directory) as location:
            stage = Path(location)
            with _lease(stage, create=True) as owned:
                if owned is None:
                    raise RuntimeError("Could not establish private import staging")
                info = stage.lstat()
                stamp = StageStamp(stage.name, *_identity(info), *_identity(owned))
                ledger = project.start_import_ledger(stamp)
                _reclaim_old(project.directory, ledger, stamp)
                yield Jobs(ledger, stage)
    finally:
        if (
            ledger is not None
            and stamp is not None
            and not (project.directory / stamp.name).exists()
        ):
            _forget(ledger, stamp)


def _reclaim_old(root: Path, ledger: ImportLedger, own: StageStamp) -> None:
    for old in ledger.other_staging(own):
        try:
            if reclaim_owned_stage(root, old):
                _forget(ledger, old)
        except (OSError, WorkspaceError):
            _logger.warning("Could not reclaim inactive import staging")


def _forget(ledger: ImportLedger, stamp: StageStamp) -> None:
    try:
        ledger.forget_staging(stamp)
    except (OSError, sqlite3.Error, ProjectChanged):
        _logger.warning("Could not clear private import staging registration")


def reclaim_owned_stage(root: Path, stamp: StageStamp) -> bool:
    if _STAGE_NAME.fullmatch(stamp.name) is None:
        return False
    stage = root / stamp.name
    try:
        info = stage.lstat()
    except FileNotFoundError:
        return True
    if not _private(stage, info, directory=True) or _identity(info) != (stamp.device, stamp.inode):
        return False
    with _lease(stage, create=False) as owned:
        if owned is None or _identity(owned) != (stamp.lease_device, stamp.lease_inode):
            return False
        current = stage.lstat()
        if _identity(current) != (stamp.device, stamp.inode):
            return False
        removable = _job_contents(stage)
        if removable is None:
            return False
        for job, files in removable:
            for file in files:
                file.unlink(missing_ok=True)
            job.rmdir()
    # Windows does not allow unlinking the lease while its descriptor remains open.
    lock = stage / _LEASE
    current = lock.lstat()
    if _identity(current) != (stamp.lease_device, stamp.lease_inode):
        return False
    lock.unlink()
    stage.rmdir()
    return True


def _job_contents(stage: Path) -> list[tuple[Path, list[Path]]] | None:
    removable: list[tuple[Path, list[Path]]] = []
    with os.scandir(stage) as jobs:
        for entry in jobs:
            if entry.name == _LEASE:
                continue
            if len(removable) >= MAX_STAGED_IMPORTS or _JOB_NAME.fullmatch(entry.name) is None:
                return None
            job = Path(entry.path)
            if not _private(job, job.lstat(), directory=True):
                return None
            with os.scandir(job) as contents:
                file = next(contents, None)
                if next(contents, None) is not None:
                    return None
                if file is not None and not _private(
                    Path(file.path), Path(file.path).lstat(), directory=False, mode=False
                ):
                    return None
            removable.append((job, [Path(file.path)] if file is not None else []))
    return removable


def _private(path: Path, info: os.stat_result, *, directory: bool, mode: bool = True) -> bool:
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            return False
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return False
    if sys.platform == "win32":
        check_access_list(path)
        return os.path.samestat(path.lstat(), info)
    return info.st_uid == os.getuid() and (not mode or not info.st_mode & 0o077)


@contextmanager
def _lease(stage: Path, *, create: bool) -> Generator[os.stat_result | None]:
    path = stage / _LEASE
    try:
        if create:
            descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
        elif sys.platform == "win32":
            descriptor = open_windows_file(path, writable=True)
        else:
            descriptor = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    except OSError:
        if create:
            raise
        yield None
        return
    try:
        if create:
            os.write(descriptor, b"1")
            os.lseek(descriptor, 0, os.SEEK_SET)
        info = os.fstat(descriptor)
        yield info if _private(path, info, directory=False) and _lock(descriptor) else None
    finally:
        os.close(descriptor)


def _lock(descriptor: int) -> bool:
    try:
        if sys.platform == "win32":
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True
