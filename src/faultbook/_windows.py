"""Windows path and access checks for local projects."""

import ntpath
import sys
from pathlib import Path, PureWindowsPath


def valid_name(name: str) -> bool:
    if not name or name.endswith((".", " ")) or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name):
        return False
    if sys.version_info >= (3, 13):
        return not ntpath.isreserved(name)
    return not PureWindowsPath(name).is_reserved()


if sys.platform == "win32":
    import stat
    from functools import cache
    from typing import TYPE_CHECKING, cast

    import ntsecuritycon
    import win32api
    import win32con
    import win32file
    import win32security

    if TYPE_CHECKING:
        from _win32typing import PySID

    _SYSTEM = "S-1-5-18"
    _ADMINISTRATORS = "S-1-5-32-544"
    _OWNER_RIGHTS = "S-1-3-4"
    _TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
    # Creating a sibling at a volume root does not confer the right to replace an ancestor.
    _REDIRECT = (
        win32con.GENERIC_ALL
        | win32con.GENERIC_WRITE
        | win32con.DELETE
        | win32con.WRITE_DAC
        | win32con.WRITE_OWNER
        | ntsecuritycon.FILE_DELETE_CHILD
        | ntsecuritycon.FILE_WRITE_ATTRIBUTES
        | ntsecuritycon.FILE_WRITE_EA
    )

    def local_path(path: Path) -> bool:
        if len(path.drive) != 2 or not all(valid_name(name) for name in path.parts[1:]):
            return False
        try:
            drive = win32file.GetDriveType(path.anchor)  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if drive != win32con.DRIVE_FIXED:
                return False
            return bool(
                win32api.GetVolumeInformation(path.anchor)[3] & win32con.FILE_PERSISTENT_ACLS
            )
        except win32api.error:
            return False

    @cache
    def _windows_user() -> str:
        token = win32security.OpenProcessToken(  # pyright: ignore[reportUnknownMemberType]
            win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
        )
        user = cast(
            "PySID",
            win32security.GetTokenInformation(token, win32security.TokenUser)[0],  # pyright: ignore[reportUnknownMemberType]
        )
        return win32security.ConvertSidToStringSid(user)

    def safe_access(path: Path, private: bool) -> bool:
        try:
            if win32api.GetFileAttributes(str(path)) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return False
            descriptor = win32security.GetFileSecurity(
                str(path), win32con.OWNER_SECURITY_INFORMATION | win32con.DACL_SECURITY_INFORMATION
            )
            owner = descriptor.GetSecurityDescriptorOwner()
            acl = descriptor.GetSecurityDescriptorDacl()
            trusted = {_windows_user(), _SYSTEM, _ADMINISTRATORS}
            if not private:
                trusted.add(_TRUSTED_INSTALLER)
            if not owner or not acl or win32security.ConvertSidToStringSid(owner) not in trusted:
                return False
            for index in range(acl.GetAceCount()):
                entry = acl.GetAce(index)
                kind, flags = entry[0]
                if kind == win32security.ACCESS_DENIED_ACE_TYPE:
                    continue
                if kind != win32security.ACCESS_ALLOWED_ACE_TYPE:
                    return False
                if not private and (flags & win32con.INHERIT_ONLY_ACE or not entry[1] & _REDIRECT):
                    continue
                if win32security.ConvertSidToStringSid(entry[2]) not in trusted | {_OWNER_RIGHTS}:
                    return False
            return True
        except win32api.error:
            raise OSError("Cannot verify directory or file access") from None
