"""The gate that holds heavy commands back while the machine has no room for them."""

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from second_brain import locks

from titrate import cli, config, gate, install
from titrate.pressure import GB

REPO = Path(__file__).resolve().parents[1]


class Machine:
    """A machine whose clock moves only when the gate sleeps, and whose memory and processors the test sets."""

    def __init__(self):
        self.now, self.level, self.busy, self.slept = 1_000_000.0, "ok", False, []

    def sleep(self, seconds):
        self.now += seconds
        self.slept.append(seconds)

    def memory(self):
        return {"level": self.level, "free": 10 * GB, "total": 32 * GB}


@pytest.fixture
def machine(monkeypatch):
    m = Machine()
    monkeypatch.setattr(gate.time, "sleep", m.sleep)
    monkeypatch.setattr(gate.time, "time", lambda: m.now)
    monkeypatch.setattr(gate.time, "monotonic", lambda: m.now)
    monkeypatch.setattr(gate.pressure, "memory", m.memory)
    monkeypatch.setattr(gate.pressure, "cpu_busy", lambda: m.busy)
    for name in ("CLAUDECODE", "BASH_DEFAULT_TIMEOUT_MS", gate.NESTED):
        monkeypatch.delenv(name, raising=False)
    config.save_settings({"gate": {"enabled": True, "heavy": 2}})
    return m


def hook(event, command, ident="t1", session="s1", took=None, tool="Bash", **call):
    data = {"hook_event_name": event, "tool_name": tool, "tool_use_id": ident, "session_id": session,
            "tool_input": {"command": command, **call}}
    if took is not None:
        data["duration_ms"] = took * 1000
    out = gate.claude_code(json.dumps(data))
    return json.loads(out)["hookSpecificOutput"] if out else None


def start(command, ident="t1", session="s1", **call):
    out = hook("PreToolUse", command, ident, session, **call)
    return out and out["permissionDecision"]


def end(command, took=None, ident="t1", event="PostToolUse", **call):
    assert hook(event, command, ident, took=took, **call) is None


def learn(command, took, times=2):
    for _ in range(times):
        end(command, took, "learning")


def state():
    path = config.config_dir() / "gate" / "state.json"
    return json.loads(path.read_text()) if path.exists() else {"running": {}, "known": {}, "refused": {}}


@pytest.mark.parametrize("command", [
    "cd x && npm test 2>&1 | tail -5", "CI=1 timeout 60 npm test -- --watch=false > out.txt", "/usr/bin/npm test",
    "bash -lc 'cd x && npm test'", 'bash -c "cd web; npm.cmd test"', "cmd /c npm test", "(cd x && npm test)",
    "if [ -f x ]; then npm test; fi", "git -C a status; npm test", "cat > a.py <<'END'\nimport os; run\nEND\nnpm test"])
def test_a_command_is_the_same_whatever_is_around_it(command):
    assert gate.parts(command) == gate.parts("npm test") != []


@pytest.mark.parametrize("one, other", [
    ("npm run build", "npm run lint"), ("python -m pytest", "python -m json.tool"), ("uv run pytest", "uv run ruff check"),
    ("bash -c 'make'", "bash -c 'npm test'"), ("timeout 60 make", "timeout 60 npm test"),
    ("python - <<END\ntrain()\nEND", "python - <<END\nprint(1)\nEND"), ("cat x | python train.py", "cat x | python show.py")])
def test_different_commands_are_told_apart(one, other):
    assert gate.parts(one) != gate.parts(other)


@pytest.mark.parametrize("command", [
    "", "cd x", "sleep 60", "git status && git -C b diff | head", "ls -la > out.txt", "FOO=1", "while true; do sleep 5; done",
    "Get-ChildItem | Select-Object -First 3", "# only a comment", "cat <<END\nnpm test\nEND"])
def test_a_command_known_to_be_quick_has_nothing_to_wait_for(command):
    assert gate.parts(command) == []


def test_a_quick_command_that_runs_another_one_is_not_quick():
    assert gate.parts('echo "$(npm test)"') and gate.parts("echo $(npm test)")


@pytest.mark.parametrize("command", [
    "titrate run -- npm test", "cd web && titrate run -- npm test", "FOO=1 titrate run -- x", "time titrate run -- x",
    '"C:\\a b\\titrate.exe" run --wait 3 -- x', "python -m titrate run -- x"])
def test_the_hook_leaves_titrate_run_to_wait_by_itself(machine, command):
    machine.level = "critical"
    assert start(command) is None
    end(command, 90)
    assert state()["running"] == {} and state()["known"] == {}


@pytest.mark.parametrize("chosen, used", [(3, 3), (True, None), (0, None), (65, None), ("3", None)])
def test_the_limit_is_the_setting_or_follows_the_machine(monkeypatch, chosen, used):
    config.save_settings({"gate": {"heavy": chosen}})
    monkeypatch.setattr(gate.os, "cpu_count", lambda: 16)
    assert gate.heavy_limit(64 * GB) == (used or 4)
    assert gate.heavy_limit(16 * GB) == (used or 2)
    assert gate.heavy_limit(4 * GB) == (used or 1)


def test_the_hook_does_nothing_until_the_gate_is_on(machine):
    config.save_settings({"gate": {"enabled": False}})
    machine.level = "critical"
    assert start("npm test") is None
    assert not (config.config_dir() / "gate").exists()


@pytest.mark.parametrize("level", ["ok", "tight"])
def test_an_unknown_command_starts_and_is_recorded_until_it_ends(machine, level):
    machine.level = level
    assert start("npm test") is None
    assert [r["weight"] for r in state()["running"].values()] == ["unknown"]
    end("npm test", 42)
    assert state()["running"] == {} and [v[:2] for v in state()["known"].values()] == [[1, 42]]


def test_only_a_failure_that_took_long_teaches_anything(machine):
    end("npm test", 1, event="PostToolUseFailure")
    assert state()["known"] == {}
    end("npm test", 60, event="PostToolUseFailure")
    assert len(state()["known"]) == 1


def test_a_heavy_command_waits_when_enough_of_them_run(machine):
    learn("npm test", 60)
    assert start("npm test", "a") is start("npm test", "b", "s2") is None
    out = hook("PreToolUse", "npm test", "c", "s3")
    assert out["permissionDecision"] == "deny" and "2 heavy commands run" in out["permissionDecisionReason"]
    assert sum(machine.slept) <= gate.HOOK_WAIT
    assert start("make", "d", "s3") is None, "an unknown one may start"
    end("npm test", 60, "a")
    assert start("npm test", "c", "s3") is None


def test_a_part_known_to_be_heavy_makes_the_whole_line_heavy(machine):
    learn("npm run build", 60)
    start("npm run build", "a"), start("npm run build", "b", "s2")
    assert start("npm run lint && npm run build", "c", "s3") == "deny"
    assert start("npm run lint", "d", "s3") is None


@pytest.mark.parametrize("level, busy", [("tight", False), ("ok", True)])
def test_only_one_heavy_command_runs_while_the_machine_is_short_of_something(machine, level, busy):
    learn("npm test", 60)
    machine.level, machine.busy = level, busy
    assert start("npm test", "a") is None
    assert start("npm test", "b", "s2") == "deny"
    machine.level, machine.busy = "ok", False
    assert start("npm test", "b", "s2") is None


def test_only_quick_commands_start_when_memory_is_nearly_gone(machine):
    learn("mytool show", 0.2)
    learn("mytool list", 0.2)
    machine.level = "critical"
    assert start("npm test") == "deny"
    assert start("git status") is start("ls | head") is start("mytool show") is start("mytool show && mytool list") is None
    assert start("mytool other") == "deny", "one program can do quick and heavy things"


def test_room_that_appears_while_waiting_is_taken(machine, monkeypatch):
    levels = iter(["critical", "ok"])
    monkeypatch.setattr(gate.pressure, "memory", lambda: {"level": next(levels), "free": GB, "total": 32 * GB})
    assert start("npm test") is None
    assert machine.slept == [gate.STEP]


def test_the_user_decides_after_three_refusals_and_a_missing_user_does_not_block_for_ever(machine):
    machine.level = "critical"
    assert [start("npm test") for _ in range(3)] == ["deny"] * 3 and state()["running"] == {}
    assert [start("npm test") for _ in range(3)] == ["ask"] * 3
    assert len(state()["running"]) == 1, "it counts, because the user may have said yes"
    assert start("npm test") is None


def test_refusals_are_counted_for_each_session_and_command_and_forgotten_after_a_start(machine):
    machine.level = "critical"
    for _ in range(3):
        start("npm test")
    assert start("npm test", session="s2") == start("make") == "deny"
    machine.level = "ok"
    assert start("npm test") is None
    machine.level = "critical"
    assert start("npm test") == "deny"


def test_an_unknown_command_counts_as_heavy_once_it_has_run_for_a_while(machine):
    learn("npm test", 60)
    start("make", "a"), start("cargo build", "b")
    assert gate.report()["heavy_running"] == 0
    machine.now += gate.RUNNING_SECONDS
    assert start("npm test", "c", "s2") == "deny"


def test_waiting_for_room_never_takes_room(machine):
    config.save_settings({"gate": {"enabled": True, "heavy": 1}})
    learn("npm test", 60)
    start("sleep 60", "a"), start("sleep 60", "b", "s2", run_in_background=True)
    start("until curl -s localhost; do sleep 5; done", "c")
    machine.now += 40
    assert start("npm test", "d", "s3") is None


def test_an_entry_ends_with_the_timeout_of_its_command(machine, monkeypatch):
    start("make", "a", timeout=200_000), start("make", "b")
    machine.now += 131
    assert list(gate._load(config.config_dir() / "gate" / "state.json")["running"]) == ["a"]
    machine.now += 80
    assert gate.report()["heavy_running"] == 0
    monkeypatch.setenv("BASH_DEFAULT_TIMEOUT_MS", "900000")
    assert gate._lifetime(None, False) == 910


def test_an_unknown_background_command_counts_at_once_but_not_against_its_own_session(machine):
    config.save_settings({"gate": {"enabled": True, "heavy": 1}})
    learn("npm test", 60)
    assert start("npm run dev", "a", run_in_background=True) is None
    end("npm run dev", 0.1, "a", run_in_background=True)
    assert len(state()["running"]) == 1 and len(state()["known"]) == 1
    assert start("npm test", "b", "s2") == start("npm run api", "c", "s2", run_in_background=True) == "deny"
    assert start("npm test", "d", "s1") is None


@pytest.mark.parametrize("command", ["sleep 30 && npm test", "npm run dev &", "npm run dev & echo started"])
def test_a_command_whose_time_says_nothing_teaches_nothing(machine, command):
    end(command, 31)
    assert state()["known"] == {}


@pytest.mark.parametrize("command", ["npm test 2>&1", "a && b", "curl 'http://x/?a=1&b=2'", '& "C:\\x\\y.exe" build'])
def test_other_uses_of_an_ampersand_are_timed(machine, command):
    end(command, 31)
    assert len(state()["known"]) == 1


def test_commands_and_sessions_are_never_written_down(machine):
    machine.level = "critical"
    start("deploy --key topsecret", session="my-session")
    machine.level = "ok"
    start("deploy --key topsecret", session="my-session")
    end("deploy --key topsecret", 30)
    start("deploy topsecret", session="my-session")
    text = (config.config_dir() / "gate" / "state.json").read_text()
    assert state()["running"] and state()["known"]
    assert not any(word in text for word in ("topsecret", "deploy", "my-session"))


def test_only_the_newest_commands_are_remembered(machine, monkeypatch):
    monkeypatch.setattr(gate, "MAX_SHAPES", 3)
    for n in range(5):
        machine.now += 1
        end(f"tool{n}", 5)
    assert set(state()["known"]) == {gate.parts(f"tool{n}")[0] for n in (2, 3, 4)}


@pytest.mark.parametrize("text", [
    "", "no json", "[]", "{}", '{"hook_event_name": "PreToolUse", "tool_name": "Bash"}',
    '{"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": 3, "tool_input": {"command": "x"}}',
    '{"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "a", "tool_input": {"command": ["x"]}}',
    '{"hook_event_name": "PreToolUse", "tool_name": "Read", "tool_use_id": "a", "tool_input": {"command": "x"}}'])
def test_input_the_gate_does_not_know_goes_through(machine, text):
    machine.level = "critical"
    assert gate.claude_code(text) == ""


@pytest.mark.parametrize("text", ["not json", "[]", '{"running": [], "known": 3, "refused": {"a": 1}}',
                                  '{"running": {"a": {"started": "x"}}, "known": {"a": [1, true, 2]}}'])
def test_a_damaged_state_file_is_started_again(machine, text):
    start("npm test")
    (config.config_dir() / "gate" / "state.json").write_text(text)
    assert start("make", "b") is None
    assert list(state()["running"]) == ["b"]


def test_a_machine_that_cannot_be_read_lets_everything_through(machine, monkeypatch):
    def fail():
        raise OSError("no counters")

    monkeypatch.setattr(gate.pressure, "memory", fail)
    assert start("npm test") is None


def test_a_lock_that_never_comes_free_does_not_stop_the_work(machine):
    machine.level = "critical"
    (config.config_dir() / "gate").mkdir(parents=True)
    with locks.file_lock(config.config_dir() / "gate" / "state.lock") as held:
        assert held and start("npm test") is None
    assert sum(machine.slept) >= gate.HOOK_WAIT - 1


def test_a_clock_that_steps_back_does_not_take_back_what_the_user_allowed(machine, monkeypatch):
    for _ in range(gate.ASK_AFTER):
        gate._refusals("s", ["npm run build"], True)
    assert gate.allow(gate.held_back()[0]["id"])
    now = time.time()
    monkeypatch.setattr(gate.time, "time", lambda: now - 1)
    assert gate.held_back() == [] and gate._was_allowed("s", ["npm run build"])
    assert not gate._was_allowed("s", ["npm run build"])   # once


def test_a_lock_taken_at_the_last_look_does_not_let_a_command_through(machine, monkeypatch):
    machine.level = "critical"
    real, looks = gate._state, []

    @contextlib.contextmanager
    def taken_after_the_first_look():
        looks.append(1)
        if len(looks) == 1:
            with real() as data:
                yield data
        else:
            machine.sleep(gate.LOCK_WAIT)
            yield None

    monkeypatch.setattr(gate, "_state", taken_after_the_first_look)
    assert "short of memory" in gate._enter(gate.Command("t1", gate.parts("npm test"), 60), 10)
    assert len(looks) > 2


def test_commands_that_start_together_are_all_counted(monkeypatch):
    config.save_settings({"gate": {"enabled": True, "heavy": 2}})
    monkeypatch.setattr(gate, "HOOK_WAIT", 5)   # a busy computer needs a moment to count all eight
    monkeypatch.setattr(gate.pressure, "memory", lambda: {"level": "ok", "free": 10 * GB, "total": 32 * GB})
    monkeypatch.setattr(gate.pressure, "cpu_busy", lambda: time.sleep(0.2) or False)
    learn("npm test", 60)
    answers = []
    threads = [threading.Thread(target=lambda n=n: answers.append(start("npm test", f"t{n}", f"s{n}"))) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(answers, key=str) == [None] * 2 + ["deny"] * 6
    assert len(state()["running"]) == 2


PY = [sys.executable, "-c"]


def test_run_passes_on_the_exit_code_and_learns(machine):
    assert gate.run([*PY, "raise SystemExit(0)"], 0) == 0
    assert state()["running"] == {} and len(state()["known"]) == 1
    assert gate.run([*PY, "raise SystemExit(3)"], 0) == 3
    assert gate.run(["no-such-program-here"], 0) == 127


def test_run_does_not_start_anything_when_memory_is_nearly_gone(machine, tmp_path, capsys):
    machine.level = "critical"
    assert gate.run([*PY, f"open({str(tmp_path / 'made')!r}, 'w')"], 5) == 75
    assert not (tmp_path / "made").exists()
    assert "not started" in capsys.readouterr().err


@pytest.mark.parametrize("inside, waited", [(False, 600), (True, gate.AGENT_WAIT)])
def test_run_starts_after_its_wait_when_only_other_commands_are_in_the_way(machine, monkeypatch, capsys, inside, waited):
    if inside:
        monkeypatch.setenv("CLAUDECODE", "1")
    argv = [*PY, "raise SystemExit(4)"]
    learn(gate.shlex.join(argv), 60)
    machine.level = "tight"
    learn("make", 60)
    start("make", "a", timeout=3_000_000)
    assert gate.run(argv, None) == 4
    assert waited - 2 * gate.STEP <= sum(machine.slept) <= waited
    assert capsys.readouterr().err.count("waiting for room") == 1


def test_a_run_inside_another_run_does_not_wait_for_it(machine, monkeypatch):
    monkeypatch.setenv(gate.NESTED, "outer")
    machine.level = "critical"
    assert gate.run([*PY, "raise SystemExit(5)"], 60) == 5
    assert machine.slept == []


def test_what_run_starts_knows_that_it_is_inside_one(machine):
    assert gate.run([*PY, f"import os, sys; sys.exit(0 if os.environ.get({gate.NESTED!r}) else 9)"], 0) == 0


@pytest.mark.skipif(os.name != "nt", reason="batch files are for Windows")
def test_run_gives_a_batch_file_its_arguments_unchanged(machine, tmp_path):
    folder = tmp_path / "with space"
    folder.mkdir()
    (folder / "show.py").write_text("import json, sys; open(sys.argv[1], 'w').write(json.dumps(sys.argv[2:])); sys.exit(6)")
    (folder / "tool.cmd").write_text(f'@"{sys.executable}" "%~dp0show.py" %*\n')
    args = ["install", "foo@^1.2.3", "a&whoami", "x|y", "a>b", "two words", "ends\\", "ends here\\", "", "a,b;c=d"]
    out = tmp_path / "out.json"
    assert gate.run([str(folder / "tool.cmd"), str(out), *args], 0) == 6
    assert json.loads(out.read_text()) == args
    assert gate.run([str(folder / "tool.cmd"), str(out), "%PATH%"], 0) == 2


@pytest.mark.skipif(os.name != "nt", reason="crash codes of Windows")
def test_run_passes_on_a_windows_crash_code():
    code = "import ctypes; ctypes.windll.kernel32.ExitProcess(0xC0000005)"
    done = subprocess.run([*PY, "import sys; from titrate import cli; sys.exit(cli.main())", "run", "--wait", "0", "--", *PY, code],
                          env={**os.environ, "PYTHONPATH": str(REPO / "src"), gate.NESTED: "x"})
    assert done.returncode == 0xC0000005


@pytest.mark.skipif(os.name == "nt", reason="signals of POSIX")
def test_run_passes_on_a_signal_the_way_shells_do():
    done = subprocess.run([*PY, "import sys; from titrate import cli; sys.exit(cli.main())", "run", "--wait", "0", "--", *PY, "import os; os.kill(os.getpid(), 9)"],
                          env={**os.environ, "PYTHONPATH": str(REPO / "src"), gate.NESTED: "x"})
    assert done.returncode == 137


def test_the_commands_turn_it_on_and_off_and_show_it(machine, capsys):
    assert cli.main(["gate", "off"]) == 0 and not gate.enabled()
    assert cli.main(["gate", "on"]) == 0 and gate.enabled()
    capsys.readouterr()
    assert cli.main(["gate"]) == 0
    assert capsys.readouterr().out == "Gate: on, memory ok (10 of 32 GB free), 0 of at most 2 heavy commands running\n"
    assert cli.main(["run"]) == 2
    assert cli.main(["run", "--wait", "0", "--", *PY, "raise SystemExit(3)"]) == 3


def test_install_adds_the_hooks_and_uninstall_takes_them_away(tmp_path):
    (tmp_path / ".claude").mkdir()
    install.install(tmp_path, "titrate", hook=False, mcp=False, packs=None, features=("gate",))
    hooks = json.loads((tmp_path / ".claude" / "settings.json").read_text())["hooks"]
    found = {event: groups[0]["hooks"][0] for event, groups in hooks.items()}
    assert set(found) == set(gate.EVENTS) and gate.enabled()
    assert {event: h.get("async", False) for event, h in found.items()} == {
        "PreToolUse": False, "PostToolUse": True, "PostToolUseFailure": True}
    assert found["PreToolUse"]["timeout"] > gate.HOOK_WAIT + 10
    install.uninstall(delete_data=False)
    assert json.loads((tmp_path / ".claude" / "settings.json").read_text()) == {}
