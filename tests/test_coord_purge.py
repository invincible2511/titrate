"""`titrate coord purge` and `titrate coord status --json`: what is erased, what stays, and what is printed."""

from __future__ import annotations

import hashlib
import io
import json
import re
import sys
from pathlib import Path

import pytest
from second_brain.files import cache_dir

from titrate import config, coord, coord_hook
from titrate.cli import main


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    (tmp_path / "proj" / ".git").mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "proj")
    monkeypatch.delenv("TITRATE_COORD_KEY", raising=False)

    def call(*words: str):
        code = main(["coord", *words])
        out = capsys.readouterr()
        return code, out.out, out.err

    return call


def join(run, name: str) -> str:
    code, out, _ = run("join", "--name", name)
    assert code == 0 and f"Joined as {name}" in out
    return out.split("Key: ")[1].splitlines()[0]


def state_text() -> str:
    return "".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted(coord.state_dir().iterdir())
                   if p.is_file())


def test_purge_a_live_session_erases_it_and_leaves_the_other(run, tmp_path):
    project = tmp_path / "proj"
    ghost, other = join(run, "ghost"), join(run, "other")
    ghost_id = coord.heartbeat(ghost)["id"]
    assert run("claim", "--key", other, "src")[0] == 0
    assert run("claim", "--key", ghost, "src")[0] == 1
    assert run("claim", "--key", ghost, "docs")[0] == 0
    assert run("send", "--key", ghost, "other", "secret plan")[0] == 0
    assert run("send", "--key", other, "all", "for everyone")[0] == 0
    assert run("inbox", "--key", ghost)[0] == 0

    assert run("purge", "ghost", "--yes")[0] == 0
    assert run("status")[1].count("ghost") == 0
    assert "other" in run("status")[1]
    assert "docs" not in run("status")[1] and "src until" in run("status")[1]
    code, _, err = run("check", "--key", ghost, "docs")
    assert code == 2 and "took this session out" in err
    assert run("inbox", "--key", other, "--all")[0] == 0
    logs = coord.log(project)
    assert any(e["who"] == "other" and e["action"] == "claim" for e in logs)
    assert any(e["action"] == "purge" for e in logs)
    assert not any("ghost" in json.dumps(e) for e in logs)
    with coord._transaction(write=False) as data:
        assert data["wants"] == []
        assert data["stopped"][ghost_id]["name"] == ""
        assert [m["text"] for m in data["messages"]] == ["for everyone"]
        for message in data["messages"]:
            assert ghost_id not in message.get("read_by", [])
    assert coord.overview(coord._key(project))["stopped"] == []
    assert "ghost" not in state_text()


def test_purge_a_stopped_session_and_a_known_key(run):
    ghost = join(run, "ghost")
    assert run("stop", "ghost")[0] == 0
    assert run("purge", "ghost", "--yes")[0] == 0
    code, _, err = run("claim", "--key", ghost, "src")
    assert code == 2 and "took this session out" in err
    code, _, err = run("purge", "ghost", "--yes")
    assert code == 2 and "nothing is kept about 'ghost'" in err


def test_purge_a_session_only_in_the_log(run, tmp_path):
    project = tmp_path / "proj"
    join(run, "ghost")
    assert run("leave", "--key", join(run, "other"))[0] == 0
    assert run("leave", "--key", coord.join(project, "leaver")["key"])[0] == 0
    assert run("purge", "leaver", "--yes")[0] == 0
    assert not any("leaver" in json.dumps(e) for e in coord.log(project))
    assert "leaver" not in state_text()


def test_name_in_another_project_stays(run, tmp_path):
    project, other = tmp_path / "proj", tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    join(run, "ghost")
    kept = coord.join(other, "ghost")
    coord.send(kept["key"], "all", "still here")
    assert run("purge", "ghost", "--yes")[0] == 0
    assert [s["name"] for s in coord.status(other)["sessions"]] == ["ghost"]
    assert "ghost" in json.dumps(coord.log(other))
    with coord._transaction(write=False) as data:
        assert [m["text"] for m in data["messages"]] == ["still here"]
    assert "ghost" not in json.dumps(coord.status(project))


def test_both_logs_are_cleaned_and_invalid_lines_stay(run, tmp_path):
    project = tmp_path / "proj"
    join(run, "ghost")
    other = coord.join(project, "other")
    coord.send(other["key"], "all", "kept message")
    folder = coord.state_dir()
    invalid = "this is not json\n[1, 2]\n"
    with open(folder / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(invalid)
    old = {"at": 1.0, "project": coord._key(project), "who": "ghost", "action": "note", "to": "other"}
    keeper = {"at": 1.0, "project": coord._key(project), "who": "other", "action": "note", "to": "all"}
    (folder / "log.1.jsonl").write_text(json.dumps(old) + "\nstill bad\n" + json.dumps(keeper) + "\n",
                                        encoding="utf-8")
    assert run("purge", "ghost", "--yes")[0] == 0
    live = (folder / "log.jsonl").read_text(encoding="utf-8")
    older = (folder / "log.1.jsonl").read_text(encoding="utf-8")
    assert invalid in live and "ghost" not in live
    assert "still bad" in older and "ghost" not in older
    assert json.dumps(keeper) in older


def test_hint_file_is_deleted_and_hints_stay_private(tmp_path, monkeypatch):
    config.save_settings({"coord": {"enabled": True}})
    project = tmp_path / "proj"
    (project / ".git").mkdir(parents=True)
    monkeypatch.chdir(project)
    session_id = "claude-session-for-purge"
    assert coord_hook.claude_code(json.dumps({"hook_event_name": "SessionStart", "session_id": session_id,
                                              "cwd": str(project)})) == ""
    [me] = coord.status(project)["sessions"]
    hint = hashlib.sha256(session_id.encode()).hexdigest()[:16]
    assert hint not in json.dumps(coord.status(project))
    assert hint not in json.dumps(coord.overview(coord._key(project)))
    seen = cache_dir() / f"seen-{hint}.json"
    seen.parent.mkdir(parents=True, exist_ok=True)
    seen.write_text("{}", encoding="utf-8")
    coord_hook.claude_code(json.dumps({"hook_event_name": "SessionEnd", "session_id": session_id, "cwd": str(project)}))
    assert coord.status(project)["sessions"] == [] and seen.exists()
    coord.purge(project, me["name"])   # it has ended, and its hints are still found
    assert not seen.exists()
    assert me["name"] not in state_text()


def test_a_session_stopped_first_and_named_in_a_warning(tmp_path, monkeypatch):
    config.save_settings({"coord": {"enabled": True}})
    project = tmp_path / "proj"
    (project / ".git").mkdir(parents=True)
    monkeypatch.chdir(project)

    def event(session: str, name: str, **more) -> str:
        return coord_hook.claude_code(json.dumps({"hook_event_name": name, "session_id": session, "cwd": str(project), **more}))

    edit = {"tool_name": "Edit", "tool_input": {"file_path": str(project / "a.py")}}
    for session in ("first", "second"):
        event(session, "SessionStart")
        event(session, "PreToolUse", **edit)
    holder = next(s["name"] for s in coord.status(project)["sessions"] if s["claims"])
    with coord._transaction(write=False) as data:
        assert any(holder in str(s.get("warned")) for s in data["sessions"].values())   # otherwise this tests nothing
    seen = [cache_dir() / f"seen-{hashlib.sha256(s.encode()).hexdigest()[:16]}.json" for s in ("first", "second")]
    seen[0].parent.mkdir(parents=True, exist_ok=True)
    for path in seen:
        path.write_text("{}", encoding="utf-8")
    coord.stop(project, holder)
    coord.purge(project, holder)
    assert holder not in state_text()
    assert [p.exists() for p in seen] == [False, True]


def test_a_name_among_several_holders_goes_and_the_others_stay(run, tmp_path):
    ghost, other, third = join(run, "ghost"), join(run, "other"), join(run, "third")
    assert run("claim", "--key", ghost, "src/a")[0] == run("claim", "--key", other, "src/b")[0] == 0
    assert run("claim", "--key", third, "src")[0] == 1
    assert "ghost and other" in state_text()
    assert run("purge", "ghost", "--yes")[0] == 0
    assert "ghost" not in state_text()
    [clash] = [e for e in coord.log(tmp_path / "proj") if e["action"] == "clash"]
    assert (clash["who"], clash["name"]) == ("third", "other")
    assert "nothing is kept" in run("purge", "ghost", "--yes")[2]


def test_a_live_session_of_that_name_is_pointed_out(run, monkeypatch):
    monkeypatch.setattr(sys, "stdin", type("Terminal", (io.StringIO,), {"isatty": lambda self: True})(""))
    monkeypatch.setattr("titrate.cli._ask_yes", lambda question: False)
    join(run, "ghost")
    code, out, _ = run("purge", "ghost")
    assert code == 1 and "ghost is at work here now" in out and "Nothing changed." in out
    assert run("status")[1].startswith("ghost ")


@pytest.mark.parametrize("fails", ["state.json", "log.jsonl"])
def test_a_failed_purge_says_so_and_a_second_one_finishes(run, monkeypatch, fails):
    ghost = join(run, "ghost")
    join(run, "other")
    assert run("send", "--key", ghost, "other", "secret plan")[0] == 0
    real = coord.router.write_atomic

    def broken(path, *args, **more):
        if path.name == fails:
            raise PermissionError(13, "Permission denied")
        return real(path, *args, **more)

    monkeypatch.setattr(coord.router, "write_atomic", broken)
    code, _, err = run("purge", "ghost", "--yes")
    assert code == 2 and "not everything could be erased" in err
    monkeypatch.setattr(coord.router, "write_atomic", real)
    assert run("purge", "ghost", "--yes")[0] == 0
    assert "ghost" not in state_text() and "secret plan" not in state_text()


def test_a_hint_file_that_cannot_be_deleted_is_found_again(tmp_path, monkeypatch):
    config.save_settings({"coord": {"enabled": True}})
    project = tmp_path / "proj"
    (project / ".git").mkdir(parents=True)
    coord_hook.claude_code(json.dumps({"hook_event_name": "SessionStart", "session_id": "one", "cwd": str(project)}))
    [me] = coord.status(project)["sessions"]
    seen = cache_dir() / f"seen-{hashlib.sha256(b'one').hexdigest()[:16]}.json"
    seen.parent.mkdir(parents=True, exist_ok=True)
    seen.write_text("{}", encoding="utf-8")
    real = Path.unlink

    def locked(self, *args, **more):
        if self == seen:
            raise PermissionError(13, "in use")
        return real(self, *args, **more)

    monkeypatch.setattr(Path, "unlink", locked)
    with pytest.raises(coord.CoordError, match="not everything could be erased"):
        coord.purge(project, me["name"])
    monkeypatch.setattr(Path, "unlink", real)
    coord.purge(project, me["name"])
    assert not seen.exists() and me["name"] not in state_text()


def hooked(event: str, session_id: str, project: Path) -> str:
    return coord_hook.claude_code(json.dumps({"hook_event_name": event, "session_id": session_id, "cwd": str(project)}))


def test_a_session_resumed_in_another_project_is_found_from_both(run, tmp_path):
    config.save_settings({"coord": {"enabled": True}})
    first, second = tmp_path / "proj", tmp_path / "second"
    (second / ".git").mkdir(parents=True)
    key = join(run, "other")
    own_key = re.search(r"with key (\S+)\. ", str(hooked("SessionStart", "one", first)))[1]
    [me] = [s for s in coord.status(first)["sessions"] if s["name"] != "other"]
    assert run("send", "--key", key, "all", "for everyone")[0] == 0
    assert "for everyone" in run("inbox", "--key", own_key)[1]
    with coord._transaction(write=False) as data:
        assert me["id"] in data["messages"][0]["read_by"]
    hooked("SessionEnd", "one", first)
    hooked("SessionStart", "one", second)
    seen = cache_dir() / f"seen-{hashlib.sha256(b'one').hexdigest()[:16]}.json"
    seen.parent.mkdir(parents=True, exist_ok=True)
    seen.write_text("{}", encoding="utf-8")
    code, out, _ = run("purge", me["name"], "--yes")
    assert code == 0 and "hint history are erased" in out and not seen.exists()
    with coord._transaction(write=False) as data:
        assert data["messages"][0]["read_by"] == [] and data["hints"] == {}
    assert len(coord.status(second)["sessions"]) == 1


def test_purge_does_not_claim_a_hint_history_it_never_found(run):
    join(run, "ghost")
    code, out, _ = run("purge", "ghost", "--yes")
    assert code == 0 and "No hint history is on record" in out and "hint history are erased" not in out


def test_a_damaged_state_file_that_cannot_be_deleted_is_found_again(run, monkeypatch):
    join(run, "ghost")
    damaged = coord.state_dir() / "state.json.bad"
    damaged.write_text('{"messages": [{"from": "ghost", "text": "secret plan"', encoding="utf-8")
    real = Path.unlink

    def locked(self, *args, **more):
        if self == damaged:
            raise PermissionError(13, "in use")
        return real(self, *args, **more)

    monkeypatch.setattr(Path, "unlink", locked)
    assert run("purge", "ghost", "--yes")[0] == 2
    for log in coord.state_dir().glob("log*.jsonl"):   # even with no log line left to go by
        real(log)
    monkeypatch.setattr(Path, "unlink", real)
    assert run("purge", "ghost", "--yes")[0] == 0
    assert not damaged.exists() and "ghost" not in state_text()


@pytest.mark.parametrize("hints", [None, [], {"x": 1}, {"0123456789abcdef": {"at": 1e9, "names": "no"}},
                                   {"0123456789abcdef": {"at": "no", "names": [["p", "ghost"]]}}])
def test_a_state_without_usable_hint_records_can_be_purged(run, hints):
    join(run, "ghost")
    path = coord.state_dir() / "state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["hints"] = hints
    path.write_text(json.dumps(data), encoding="utf-8")
    assert run("purge", "ghost", "--yes")[0] == 0
    assert "ghost" not in state_text()


def test_unknown_name_and_reserved_names_exit_2(run):
    join(run, "ghost")
    assert run("purge", "ghost", "--yes")[0] == 0   # leaves a record without a name
    for name in ("nobody", "you", "all", ""):
        code, _, err = run("purge", name, "--yes")
        assert code == 2
        assert f"nothing is kept about {name!r}" in err


def test_without_yes_and_no_terminal_exits_2_and_changes_nothing(run, monkeypatch):
    join(run, "ghost")
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    before = state_text()
    code, out, err = run("purge", "ghost")
    assert code == 2 and out == ""
    assert "purge cannot be undone; add --yes to confirm" in err
    assert state_text() == before


def test_status_json_has_the_keys_and_no_secret(run):
    key = join(run, "ghost")
    assert run("claim", "--key", key, "src")[0] == 0
    join(run, "other")
    assert run("stop", "other")[0] == 0
    code, out, err = run("status", "--json")
    assert code == 0 and err == ""
    summary = json.loads(out)
    assert set(summary) == {"project", "paused", "sessions", "wants", "stopped", "unread", "held", "labels"}
    assert summary["project"] == coord.project_key(coord.project_root(Path.cwd()))
    assert isinstance(summary["paused"], bool) and isinstance(summary["unread"], int)
    assert isinstance(summary["held"], list)
    assert [s["name"] for s in summary["sessions"]] == ["ghost"]
    assert key not in out and "key_hash" not in out
    assert coord._hash(key) not in out
