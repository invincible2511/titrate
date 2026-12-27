"""How short of memory the machine is."""

import pytest

from titrate import pressure
from titrate.pressure import GB


@pytest.mark.parametrize("free, total, level", [
    (10, 32, "ok"), (4, 32, "tight"), (1.5, 32, "critical"),
    (1.4, 8, "tight"), (0.45, 8, "critical"),           # the floors
    (0.4, 1, "ok"), (0.2, 1, "tight"), (0.1, 1, "critical"),   # lower on a very small machine
])
def test_level_depends_on_the_share_and_the_amount_that_is_free(free, total, level):
    assert pressure._level(free * GB, total * GB) == level


def linux(root, free=16, total=32, **files):
    kb = 1024 ** 2
    files = {"proc/meminfo": f"MemTotal: {total * kb} kB\nMemFree: 1 kB\nMemAvailable: {free * kb} kB\nHugePages_Total: 0\n",
             **{name.replace("__", "/"): text for name, text in files.items()}}
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return pressure._linux(root)


def test_linux_reads_meminfo(tmp_path):
    assert linux(tmp_path) == {"level": "ok", "free": 16 * GB, "total": 32 * GB}


@pytest.mark.parametrize("some, full, level", [(2, 0, "ok"), (12, 1, "tight"), (40, 25, "critical")])
def test_linux_counts_the_time_tasks_wait_for_memory(tmp_path, some, full, level):
    stall = (f"some avg10={some}.00 avg60=0.00 avg300=0.00 total=1\nfull avg10={full}.00 avg60=0.00 avg300=0.00 total=1\n")
    assert linux(tmp_path, proc__pressure__memory=stall)["level"] == level


@pytest.mark.parametrize("folder, limit, used, cache", [
    ("sys/fs/cgroup/", "memory.max", "memory.current", "inactive_file"),
    ("sys/fs/cgroup/memory/", "memory.limit_in_bytes", "memory.usage_in_bytes", "total_inactive_file"),
])
def test_linux_uses_the_limit_of_a_container(tmp_path, folder, limit, used, cache):
    now = linux(tmp_path, **{folder + limit: f"{4 * GB}\n", folder + used: f"{3 * GB}\n",
                             folder + "memory.stat": f"anon 5\n{cache} {GB}\n"})
    assert now == {"level": "ok", "free": 2 * GB, "total": 4 * GB}


def test_linux_ignores_a_group_without_a_limit(tmp_path):
    now = linux(tmp_path, **{"sys/fs/cgroup/memory.max": "max\n", "sys/fs/cgroup/memory.current": "5\n"})
    assert now["total"] == 32 * GB


def test_this_machine_can_be_read():
    now = pressure.memory()
    assert now["level"] in pressure.LEVELS and 0 < now["free"] <= now["total"]
    assert pressure.cpu_busy() in (True, False)
