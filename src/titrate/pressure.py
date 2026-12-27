"""How short of memory this machine is, from the operating system's own counters. Standard library only."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

GB = 1024 ** 3
OK, TIGHT, CRITICAL = "ok", "tight", "critical"
LEVELS = (OK, TIGHT, CRITICAL)


def _level(free: float, total: float) -> str:
    """5% is too little to start anything in on a small machine, so there is a floor, lower again on a very small one."""
    if free < max(0.05 * total, min(0.5 * GB, 0.15 * total)):
        return CRITICAL
    return TIGHT if free < max(0.15 * total, min(1.5 * GB, 0.3 * total)) else OK


def _worst(*levels: str) -> str:
    return max(levels, key=LEVELS.index)


def _windows() -> dict:
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                    *((n, ctypes.c_ulonglong) for n in ("total", "free", "commit", "commit_free", "virtual", "virtual_free",
                                                        "extended"))]

    s = Status()
    s.length = ctypes.sizeof(s)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
        raise OSError("GlobalMemoryStatusEx failed")
    # Windows ends programs when commit (memory plus page file) runs out, however much memory looks free
    commit = CRITICAL if s.commit_free < max(0.05 * s.commit, 0.5 * GB) else TIGHT if s.commit_free < 0.1 * s.commit else OK
    return {"level": _worst(_level(s.free, s.total), commit), "free": s.free, "total": s.total}


def _stalled(text: str, kind: str) -> float:
    """avg10 of a /proc/pressure line: the share of the last 10 seconds that tasks waited for memory."""
    for line in text.splitlines():
        if line.startswith(kind + " "):
            return float(line.split("avg10=")[1].split()[0])
    return 0.0


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="ascii", errors="replace")
    except OSError:
        return ""


def _linux(root: Path = Path("/")) -> dict:
    info = {}
    for line in (root / "proc/meminfo").read_text(encoding="ascii").splitlines():
        name, _, value = line.partition(":")
        info[name] = int(value.split()[0]) * 1024
    total, free = info["MemTotal"], info["MemAvailable"]
    group = root / "sys/fs/cgroup"   # a container's own limit, when it has one; the second set of names is cgroup v1
    for limit, used, stat, cached in (("memory.max", "memory.current", "memory.stat", "inactive_file "),
                                      ("memory/memory.limit_in_bytes", "memory/memory.usage_in_bytes", "memory/memory.stat",
                                       "total_inactive_file ")):
        most, now = _read(group / limit).strip(), _read(group / used).strip()
        if most.isdigit() and now.isdigit() and int(most) < total:
            cache = next((int(x.split()[1]) for x in _read(group / stat).splitlines() if x.startswith(cached)), 0)
            total = int(most)
            free = min(free, max(0, total - int(now) + cache))
    stall = _read(root / "proc/pressure/memory")
    waiting = CRITICAL if _stalled(stall, "full") >= 20 else TIGHT if _stalled(stall, "some") >= 10 else OK
    return {"level": _worst(_level(free, total), waiting), "free": free, "total": total}


def _macos() -> dict:
    import ctypes

    libc = ctypes.CDLL(None)

    def number(name: str, kind) -> int:
        value = kind()
        size = ctypes.c_size_t(ctypes.sizeof(value))
        if libc.sysctlbyname(name.encode(), ctypes.byref(value), ctypes.byref(size), None, ctypes.c_size_t(0)):
            raise OSError(f"sysctl {name} failed")
        return value.value

    # macOS compresses and swaps early, so its own verdict says more than the free memory does
    verdict = number("kern.memorystatus_vm_pressure_level", ctypes.c_int)
    total = number("hw.memsize", ctypes.c_uint64)
    free = total * number("kern.memorystatus_level", ctypes.c_int) // 100
    return {"level": {1: OK, 2: TIGHT}.get(verdict, CRITICAL if verdict >= 4 else OK), "free": free, "total": total}


def memory() -> dict:
    """{"level": ok, tight or critical, "free": bytes, "total": bytes}. Raises when this system cannot say."""
    if os.name == "nt":
        return _windows()
    return _macos() if sys.platform == "darwin" else _linux()


def cpu_busy() -> bool:
    """Whether the processors already have more work than they can do."""
    if os.name != "nt":
        return os.getloadavg()[0] > 1.5 * (os.cpu_count() or 1)
    import ctypes

    def times() -> tuple[int, int]:
        idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            raise OSError("GetSystemTimes failed")
        return idle.value, kernel.value + user.value   # kernel time includes idle time

    idle, total = times()
    time.sleep(0.2)
    idle2, total2 = times()
    return total2 > total and (idle2 - idle) / (total2 - total) < 0.1
