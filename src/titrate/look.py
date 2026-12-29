"""How Titrate looks in a terminal: a few colours and marks, and plain text wherever those would not be read.

Only what a person sees is styled. Piped output stays as it was, because programs and AI sessions read it.
"""

from __future__ import annotations

import os
import sys

STYLES = {"bold": "1", "soft": "2", "brand": "38;5;33", "good": "32", "warn": "33", "bad": "31"}   # brand: cobalt
MARKS = {"good": ("\u2713", "ok"), "warn": ("!", "!"), "bad": ("\u2717", "x"), "off": ("\u25cb", "-"), "on": ("\u25cf", "*")}


def person(stream=None) -> bool:
    """Whether somebody reads this in a terminal."""
    stream = sys.stdout if stream is None else stream
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):   # closed, or replaced by something simpler
        return False


def redraws(stream=None) -> bool:
    """Whether the terminal can move its cursor, which a menu needs."""
    if os.environ.get("TERM") == "dumb" or not person(stream):
        return False
    return os.name != "nt" or _windows_codes(sys.stdout if stream is None else stream)


def colour(stream=None) -> bool:
    return not os.environ.get("NO_COLOR") and redraws(stream)


def _windows_codes(stream) -> bool:
    """Windows Terminal understands colours at once; the older console has to be asked."""
    if os.environ.get("WT_SESSION") or os.environ.get("TERM"):
        return True
    try:
        import ctypes
        import msvcrt

        kernel, mode = ctypes.windll.kernel32, ctypes.c_uint32()
        handle = msvcrt.get_osfhandle(stream.fileno())
        return bool(kernel.GetConsoleMode(handle, ctypes.byref(mode)) and kernel.SetConsoleMode(handle, mode.value | 4))
    except (AttributeError, OSError, ValueError):
        return False


def paint(text: str, *styles: str, stream=None) -> str:
    if not styles or not text or not colour(stream):
        return text
    return f"\x1b[{';'.join(STYLES[s] for s in styles)}m{text}\x1b[0m"


def mark(kind: str, stream=None) -> str:
    """A coloured sign, which always stands beside words that say the same."""
    encoding = getattr(sys.stdout if stream is None else stream, "encoding", None) or "ascii"
    sign, plain = MARKS[kind]
    try:
        sign.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        sign = plain
    return paint(sign, {"on": "good", "off": "soft"}.get(kind, kind), stream=stream)
