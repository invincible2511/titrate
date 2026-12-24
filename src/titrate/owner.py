"""Who owns a file: this user, or someone else who could have planted it in a folder anyone may write to.

Cheap to import, so the hook can use it: ctypes loads only on Windows, on the first check.
"""

from __future__ import annotations

import functools
import os
import re
from pathlib import Path


@functools.cache
def _windows_api():
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD,
                                             ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_void_p,
                                             ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                           ctypes.POINTER(wintypes.DWORD)]
    advapi.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    advapi.IsWellKnownSid.argtypes = [ctypes.c_void_p, ctypes.c_int]
    advapi.CheckTokenMembership.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL)]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    return ctypes, wintypes, advapi, kernel


def _windows_owner(path: Path) -> bool | None:
    """True when the owner is this user, False for anyone else, None when the file system records no owner (FAT,
    exFAT, some network shares). Raises OSError when it cannot be read."""
    ctypes, _, advapi, kernel = _windows_api()
    owner, sd = ctypes.c_void_p(), ctypes.c_void_p()
    # SE_FILE_OBJECT = 1, OWNER_SECURITY_INFORMATION = 1
    err = advapi.GetNamedSecurityInfoW(str(path), 1, 1, ctypes.byref(owner), None, None, None, ctypes.byref(sd))
    if err:
        raise OSError(None, ctypes.FormatError(err), str(path))
    try:
        return windows_sid_is_me(owner) if owner else None
    finally:
        kernel.LocalFree(sd)   # owner points into sd


def windows_owner_is_me(path: Path) -> bool:
    try:
        return bool(_windows_owner(path))
    except OSError:
        return False


def windows_sid_is_me(sid) -> bool:
    """The SID is this user's, or the Administrators group while this process runs elevated, as Git for Windows
    decides: an elevated session (a CI runner, an admin shell) creates files owned by Administrators."""
    ctypes, wintypes, advapi, kernel = _windows_api()
    token = wintypes.HANDLE()
    try:
        if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
            return False
        size = wintypes.DWORD()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser: asks for the size
        buf = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 1, buf, size, ctypes.byref(size)):
            return False
        me = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_USER starts with the user's SID pointer
        if advapi.EqualSid(sid, me):
            return True
    finally:
        if token:
            kernel.CloseHandle(token)
    member = wintypes.BOOL()
    # WinBuiltinAdministratorsSid = 26; a filtered (not elevated) token holds the group deny-only, so not a member
    return bool(advapi.IsWellKnownSid(sid, 26) and advapi.CheckTokenMembership(None, sid, ctypes.byref(member))
                and member.value)


def owner_is_me(path: Path) -> bool:
    if os.name == "nt":
        return windows_owner_is_me(path)
    return os.stat(path).st_uid == os.getuid()


def owned(*paths: Path) -> bool:
    """Every path is owned by this user (on Windows also by Administrators while elevated), as git's safe.directory
    check wants. False when unsure."""
    try:
        return all(owner_is_me(p) for p in paths)
    except (OSError, AttributeError, ValueError):
        return False


NO_OWNER = "this drive records no owner"
REMOTE = "network or WSL path: ownership cannot be confirmed"
OTHER = "owned by another user"
UNREADABLE = "its owner cannot be read"
# Linux file system types whose owners are not the files' real ones: shares, the Windows drives WSL sees, and FAT
_REMOTE_FS = {"nfs", "nfs4", "cifs", "smb3", "smbfs", "9p", "drvfs", "v9fs", "fuse.sshfs", "afs", "ceph", "glusterfs"}
_NO_OWNER_FS = {"vfat", "exfat", "msdos", "fuseblk", "ntfs", "ntfs3"}
MOUNTS = "/proc/self/mounts"


def not_owned_why(*paths: Path) -> str | None:
    """None when owned(*paths); otherwise why not, for people. Only the failing case looks at the drive."""
    for p in paths:
        try:
            if owner_is_me(p):
                continue
        except (OSError, AttributeError, ValueError):
            return UNREADABLE
        try:
            return _windows_why(p) if os.name == "nt" else _posix_why(p)
        except (OSError, AttributeError, ValueError):
            return OTHER
    return None


def _windows_why(path: Path) -> str:
    *_, kernel = _windows_api()
    # a UNC path (\\server\share, \\wsl.localhost\...) or a mapped drive: DRIVE_REMOTE = 4
    if str(path).startswith("\\\\") or kernel.GetDriveTypeW(path.anchor) == 4:
        return REMOTE
    return NO_OWNER if _windows_owner(path) is None else OTHER


def _posix_why(path: Path) -> str:
    """By the type of the file system holding path, from /proc/self/mounts (Linux only; elsewhere OTHER)."""
    try:
        with open(MOUNTS, encoding="utf-8", errors="replace") as f:
            mounts = f.read(1_000_000)
    except OSError:
        return OTHER
    text, best, kind = str(path), "", ""
    for line in mounts.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        where = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), parts[1])   # octal escapes: \040 is a space
        if (text == where or text.startswith(where.rstrip("/") + "/")) and len(where) >= len(best):
            best, kind = where, parts[2]
    return REMOTE if kind in _REMOTE_FS else NO_OWNER if kind in _NO_OWNER_FS else OTHER
