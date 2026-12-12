import os
import stat
from pathlib import Path


def ensure_directory(directory: Path, *, create: bool = False, private: bool = False) -> Path:
    directory = _ensure_parents(directory.absolute(), create=create)
    info = _inspect_directory(directory, create=create)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError("Expected an owned directory protected from other writers")
    if private and info.st_mode & 0o077:
        raise ValueError("Expected a directory accessible only to its owner")
    return directory


def _ensure_parents(directory: Path, *, create: bool) -> Path:
    # Check each parent before trusting or creating its child.
    for parent in reversed(directory.parents):
        info = _inspect_directory(parent, create=create)
        if info.st_uid == 0 and stat.S_ISLNK(info.st_mode):
            target = parent.resolve(strict=True) / directory.relative_to(parent)
            return _ensure_parents(target, create=create)
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid not in (0, os.getuid())
            or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)
        ):
            raise ValueError("Expected a directory protected from other writers")
    return directory


def _inspect_directory(path: Path, *, create: bool) -> os.stat_result:
    try:
        return path.lstat()
    except FileNotFoundError:
        if not create:
            raise
        path.mkdir(mode=0o700, exist_ok=True)
        return path.lstat()
