import os
import stat
from pathlib import Path

from _workspace import WorkspaceError, check_access_list, ensure_workspace, inspect_directory


def ensure_directory(directory: Path, *, create: bool = False, private: bool = False) -> Path:
    directory = directory.absolute()
    directory = ensure_workspace(directory.parent, create=create) / directory.name
    info = inspect_directory(directory, create=create)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise WorkspaceError("Expected an owned directory protected from other writers")
    if private and info.st_mode & 0o077:
        raise WorkspaceError("Expected a directory accessible only to its owner")
    check_access_list(directory)
    return directory
