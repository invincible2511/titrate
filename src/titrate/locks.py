"""Exclusive file locks that work on Windows and POSIX, kept apart from the memory store so hooks import them cheaply."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path


def _lock(fd: int) -> bool:
    """Take the writer lock without waiting. flock on POSIX, as knowledge-mcp does, so the two exclude each other."""
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _unlock(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        with contextlib.suppress(OSError):
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)  # Windows may release a closed handle's lock only later
    os.close(fd)


@contextlib.contextmanager
def file_lock(path: Path):
    """True while this process holds an exclusive lock on path, False when another holder has it. Never waits."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    if not _lock(fd):
        os.close(fd)
        yield False
        return
    try:
        yield True
    finally:
        _unlock(fd)
