import os
import stat
from pathlib import Path


def protected_directory(directory: Path, *, create: bool = False) -> Path:
    directory = directory.absolute()
    # Check parents first so another account cannot replace a checked child.
    for folder in (*reversed(directory.parents), directory):
        try:
            info = folder.lstat()
        except FileNotFoundError:
            if not create:
                raise
            folder.mkdir(mode=0o700, exist_ok=True)
            info = folder.lstat()
        parent = folder != directory
        if parent and info.st_uid == 0 and stat.S_ISLNK(info.st_mode):
            target = folder.resolve(strict=True) / directory.relative_to(folder)
            return protected_directory(target, create=create)
        trusted = info.st_uid == os.getuid() or (parent and info.st_uid == 0)
        shared = info.st_mode & 0o022 and not (parent and info.st_mode & stat.S_ISVTX)
        if not stat.S_ISDIR(info.st_mode) or not trusted or shared:
            raise ValueError("Expected a directory protected from other writers")
    return directory
