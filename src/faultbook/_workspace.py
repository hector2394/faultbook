"""Filesystem checks shared with the standalone case study."""

import ctypes
import errno
import os
import stat
import sys
from functools import cache
from pathlib import Path

if sys.platform == "win32":
    from faultbook import _windows

OTHER_WRITERS = stat.S_IWGRP | stat.S_IWOTH
NON_OWNER_ACCESS = stat.S_IRWXG | stat.S_IRWXO


class WorkspaceError(ValueError):
    """A safe path diagnostic that can be shown at the command line."""


def ensure_workspace(path: Path, *, create: bool = False) -> Path:
    path = path.absolute()
    if sys.platform == "win32" and not _windows.local_path(path):
        raise WorkspaceError("Expected a local workspace with verifiable access controls")
    # Validate each parent before trusting or creating its child.
    for folder in (*reversed(path.parents), path):
        info = inspect_directory(folder, create=create)
        if sys.platform == "win32":
            if not stat.S_ISDIR(info.st_mode):
                raise WorkspaceError("Expected a workspace directory")
            check_access_list(folder, private=folder == path)
            continue
        if stat.S_ISLNK(info.st_mode) and info.st_uid == 0:
            target = folder.resolve(strict=True) / path.relative_to(folder)
            return ensure_workspace(target, create=create)
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid not in (0, os.getuid())
            or (info.st_mode & OTHER_WRITERS and not info.st_mode & stat.S_ISVTX)
        ):
            raise WorkspaceError("Expected a workspace directory protected from other writers")
        check_access_list(folder)
    return path


def inspect_directory(path: Path, *, create: bool) -> os.stat_result:
    try:
        return path.lstat()
    except FileNotFoundError:
        if not create:
            raise
        path.mkdir(mode=0o700, exist_ok=True)
        return path.lstat()


def check_access_list(path: Path, *, private: bool = True) -> None:
    try:
        if sys.platform == "win32":
            has_grants = not _windows.safe_access(path, private)
        elif sys.platform == "darwin":
            has_grants = _has_macos_grants(path)
        else:
            names = os.listxattr(path, follow_symlinks=False)
            has_grants = bool({"system.posix_acl_access", "system.posix_acl_default"} & set(names))
    except OSError:
        raise WorkspaceError("Cannot verify directory or file access") from None
    if has_grants:
        raise WorkspaceError("Unexpected access grants on a directory or file")


# Darwin sys/acl.h exposes extended grants separately from the Unix permission bits.
_ACL_TYPE_EXTENDED = 0x100
_ACL_EXTENDED_ALLOW = 1
_ACL_FIRST_ENTRY = 0
_ACL_NEXT_ENTRY = -1


@cache
def _load_acl_library() -> ctypes.CDLL:
    library = ctypes.CDLL(None, use_errno=True)
    library.acl_get_link_np.argtypes = [ctypes.c_char_p, ctypes.c_int]
    library.acl_get_link_np.restype = ctypes.c_void_p
    library.acl_get_entry.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    library.acl_get_tag_type.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
    library.acl_free.argtypes = [ctypes.c_void_p]
    return library


def _has_macos_grants(path: Path) -> bool:
    library = _load_acl_library()
    acl = library.acl_get_link_np(os.fsencode(path), _ACL_TYPE_EXTENDED)
    if not acl:
        if ctypes.get_errno() == errno.ENOENT:
            return False
        raise OSError("Could not inspect access list")
    try:
        entry = ctypes.c_void_p()
        tag = ctypes.c_int()
        position = _ACL_FIRST_ENTRY
        while library.acl_get_entry(acl, position, ctypes.byref(entry)) == 0:
            if library.acl_get_tag_type(entry, ctypes.byref(tag)) != 0:
                raise OSError("Could not inspect access entry")
            if tag.value == _ACL_EXTENDED_ALLOW:
                return True
            position = _ACL_NEXT_ENTRY
        if ctypes.get_errno() != errno.EINVAL:
            raise OSError("Could not enumerate access list")
        return False
    finally:
        library.acl_free(acl)
