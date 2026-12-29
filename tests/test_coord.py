"""Coordination between sessions: joining, claims, messages, expiry and a damaged or unreadable state file."""

from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from second_brain import locks

from titrate import coord


@pytest.fixture
def clock(monkeypatch):
    now = [1_000_000.0]
    monkeypatch.setattr(coord.time, "time", lambda: now[0])
    return now


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    return root


def join(project: Path, name: str | None = None, tool: str = "cli") -> dict:
    return coord.join(project, name=name, tool=tool)


def test_join_without_name_numbers_sessions(project):
    first = join(project)
    second = join(project)
    other = join(project, tool="opencode")
    assert first["name"] == "cli-1"
    assert second["name"] == "cli-2"
    assert other["name"] == "opencode-1"
    assert set(first) == {"id", "name", "key", "project"}
    assert len(first["key"]) >= 20
    assert coord.heartbeat(first["key"])["id"] == first["id"]


def test_a_stopped_name_is_not_given_out_again(project):
    first = join(project)["name"]
    coord.stop(project, first)
    assert join(project)["name"] != first


def test_join_names_clash_and_invalid_values(project, tmp_path):
    first = join(project, "alpha")
    assert first["name"] == "alpha"
    with pytest.raises(coord.CoordError, match="already used"):
        join(project, "alpha")
    for bad in ("Upper", "has space", "-lead", "a_b", "x" * 33, ""):
        with pytest.raises(coord.CoordError):
            join(project, bad)
    with pytest.raises(coord.CoordError):
        join(project, tool="Bad Tool")
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    assert join(other, "alpha")["name"] == "alpha"


def test_key_works_and_wrong_key_fails(project):
    session = join(project, "alpha")
    public = coord.heartbeat(session["key"])
    assert public["id"] == session["id"]
    assert public["name"] == "alpha"
    assert "key_hash" not in public
    with pytest.raises(coord.CoordError, match="not known or has expired"):
        coord.heartbeat("wrong-key")


def test_heartbeat_keeps_alive_and_expiry_removes_session_and_claims(project, clock):
    alive = join(project, "alive")
    coord.claim(alive["key"], ["src/a.py"], minutes=60)

    clock[0] += coord.SESSION_TTL - 10
    coord.heartbeat(alive["key"])
    clock[0] += coord.SESSION_TTL - 10
    coord.heartbeat(alive["key"])
    assert [s["name"] for s in coord.status(project)["sessions"]] == ["alive"]

    clock[0] += 60 * 60 + 1
    assert coord.status(project)["sessions"] == []
    fresh = join(project, "fresh")
    result = coord.claim(fresh["key"], ["src/a.py"])
    assert result["claimed"] == ["src/a.py"]
    assert result["conflicts"] == []
    with pytest.raises(coord.CoordError, match="not known or has expired"):
        coord.heartbeat(alive["key"])


def test_claims_overlap_by_prefix_and_conflicts_are_reported_not_taken(project):
    a = join(project, "a")
    b = join(project, "b")
    first = coord.claim(a["key"], ["src"], reason="working here")
    assert first == {"claimed": ["src"], "conflicts": []}

    result = coord.claim(b["key"], ["src/a.py"])
    assert result["claimed"] == []
    assert len(result["conflicts"]) == 1
    conflict = result["conflicts"][0]
    assert conflict["path"] == "src/a.py"
    assert conflict["held_by"] == "a"
    assert conflict["reason"] == "working here"
    assert conflict["until"] > 0

    reverse = coord.claim(b["key"], ["src/sub"])
    assert reverse["claimed"] == []

    c = join(project, "c")
    assert coord.claim(c["key"], ["src/sub/file.py"])["conflicts"][0]["held_by"] == "a"
    mixed = coord.claim(b["key"], ["src/a.py", "other.py", "srcx"])
    assert mixed["claimed"] == ["other.py", "srcx"]
    assert [c["path"] for c in mixed["conflicts"]] == ["src/a.py"]


def test_claim_renewal_updates_until_and_reason(project, clock):
    a = join(project, "a")
    coord.claim(a["key"], ["src/a.py"], minutes=30, reason="first")
    clock[0] += 100
    renewed = coord.claim(a["key"], ["src/a.py"], minutes=10, reason="  second  ")
    assert renewed == {"claimed": ["src/a.py"], "conflicts": []}
    claims = coord.status(project)["sessions"][0]["claims"]
    assert len(claims) == 1
    assert claims[0]["path"] == "src/a.py"
    assert claims[0]["until"] == clock[0] + 10 * 60
    assert claims[0]["reason"] == "second"


def test_claim_minutes_clamped_and_reason_truncated(project, clock):
    a = join(project, "a")
    coord.claim(a["key"], ["one"], minutes=0, reason="  " + "x" * 300)
    coord.claim(a["key"], ["two"], minutes=coord.MAX_CLAIM_MINUTES + 100)
    claims = {c["path"]: c for c in coord.status(project)["sessions"][0]["claims"]}
    assert claims["one"]["until"] == clock[0] + 60
    assert len(claims["one"]["reason"]) == 200
    assert claims["one"]["reason"] == "x" * 200
    assert claims["two"]["until"] == clock[0] + coord.MAX_CLAIM_MINUTES * 60


def test_claim_paths_normalized_relative(project):
    a = join(project, "a")
    absolute = str(project / "src" / "a.py")
    result = coord.claim(a["key"], [absolute, "src/b.py"])
    assert result["claimed"] == ["src/a.py", "src/b.py"]
    paths = [c["path"] for c in coord.status(project)["sessions"][0]["claims"]]
    assert paths == ["src/a.py", "src/b.py"]
    assert coord._relative(project, "c:/proj", str(project / "Src" / "File.py")) == "src/file.py"


def test_claim_outside_project_refused(project, tmp_path):
    a = join(project, "a")
    outside = str(tmp_path / "elsewhere.py")
    with pytest.raises(coord.CoordError):
        coord.claim(a["key"], [outside])
    with pytest.raises(coord.CoordError):
        coord.claim(a["key"], ["."])
    with pytest.raises(coord.CoordError):
        coord.claim(a["key"], ["../escape.py"])


def test_release_one_and_all(project):
    a = join(project, "a")
    coord.claim(a["key"], ["src/a.py", "src/b.py", "src/c.py"])
    one = coord.release(a["key"], ["src/b.py"])
    assert one == ["src/b.py"]
    remaining = [c["path"] for c in coord.status(project)["sessions"][0]["claims"]]
    assert remaining == ["src/a.py", "src/c.py"]
    all_ = coord.release(a["key"])
    assert sorted(all_) == ["src/a.py", "src/c.py"]
    assert coord.status(project)["sessions"][0]["claims"] == []
    assert coord.release(a["key"]) == []
    b = join(project, "b")
    coord.claim(b["key"], ["src/a.py"])
    assert coord.release(b["key"], ["not/held.py"]) == []


def test_check_with_and_without_key(project, tmp_path):
    a = join(project, "a")
    b = join(project, "b")
    coord.claim(a["key"], ["src/a.py"], reason="edit")
    conflicts = coord.check(project, ["src/a.py"])
    assert len(conflicts) == 1
    assert conflicts[0]["held_by"] == "a"
    assert conflicts[0]["reason"] == "edit"
    assert coord.check(project, ["src/a.py"], key=b["key"])[0]["held_by"] == "a"
    assert coord.check(project, ["src/a.py"], key=a["key"]) == []
    assert coord.check(project, ["free.py"]) == []

    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    c = join(other, "c")
    assert coord.claim(c["key"], ["src/a.py"])["claimed"] == ["src/a.py"]
    assert [x["held_by"] for x in coord.check(other, ["src/a.py"])] == ["c"]
    assert [x["held_by"] for x in coord.check(project, ["src/a.py"])] == ["a"]


def test_claim_expiry_after_until(project, clock):
    a = join(project, "a")
    coord.claim(a["key"], ["src/a.py"], minutes=1)
    clock[0] += 61
    coord.heartbeat(a["key"])
    b = join(project, "b")
    result = coord.claim(b["key"], ["src/a.py"])
    assert result["claimed"] == ["src/a.py"]
    a_status = next(s for s in coord.status(project)["sessions"] if s["name"] == "a")
    assert a_status["claims"] == []


def test_send_to_name_all_unknown_and_self(project, tmp_path):
    a = join(project, "a")
    join(project, "b")
    message = coord.send(a["key"], "b", "  hello  ")
    assert message["from"] == "a"
    assert message["to"] == "b"
    assert message["kind"] == "note"
    assert message["text"] == "hello"
    assert message["read_by"] == []
    assert message["project"] == a["project"]
    assert message["from_id"] == a["id"]
    all_ = coord.send(a["key"], "all", "everyone", kind="note")
    assert all_["to"] == "all"
    with pytest.raises(coord.CoordError):
        coord.send(a["key"], "nobody", "hi")
    with pytest.raises(coord.CoordError):
        coord.send(a["key"], "a", "hi")
    with pytest.raises(coord.CoordError):
        coord.send(a["key"], "b", "   ")
    with pytest.raises(coord.CoordError):
        coord.send(a["key"], "b", "x" * (coord.MAX_TEXT + 1))
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    d = join(other, "d")
    with pytest.raises(coord.CoordError):
        coord.send(a["key"], "d", "hi")
    assert d["key"]


def test_inbox_ordering_unread_filtering_and_marking(project, tmp_path, clock):
    a = join(project, "a")
    b = join(project, "b")
    c = join(project, "c")
    coord.send(a["key"], "all", "mine")
    clock[0] += 1
    coord.send(b["key"], "a", "first")
    clock[0] += 1
    coord.send(c["key"], "all", "second")
    clock[0] += 1
    coord.send(a["key"], "b", "not for a")
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    d = join(other, "d")
    coord.send(d["key"], "all", "other project")

    messages = coord.inbox(a["key"])
    assert [m["text"] for m in messages] == ["first", "second"]
    assert all(a["id"] in m["read_by"] for m in messages)
    assert coord.inbox(a["key"]) == []

    clock[0] += 1
    coord.send(b["key"], "a", "third")
    unread = coord.inbox(a["key"], mark_read=False)
    assert [m["text"] for m in unread] == ["third"]
    assert coord.inbox(a["key"])[0]["text"] == "third"
    assert [m["text"] for m in coord.inbox(a["key"], unread_only=False)] == ["first", "second", "third"]


def test_messages_old_are_pruned_and_newest_kept(project, clock, monkeypatch):
    monkeypatch.setattr(coord, "MAX_MESSAGES", 3)
    a = join(project, "a")
    for i in range(5):
        clock[0] += 1
        coord.send(a["key"], "all", f"m{i}")
    b = join(project, "b")
    assert [m["text"] for m in coord.inbox(b["key"], unread_only=False)] == ["m2", "m3", "m4"]
    clock[0] += coord.MESSAGE_DAYS * 24 * 60 * 60 + 1
    c = join(project, "c")
    assert coord.inbox(c["key"], unread_only=False) == []


def test_handoff_releases_claims_and_reaches_others(project):
    a = join(project, "a")
    b = join(project, "b")
    coord.claim(a["key"], ["src/a.py", "src/b.py"])
    message = coord.handoff(a["key"], "  leaving now  ")
    assert message["kind"] == "handoff"
    assert message["to"] == "all"
    assert message["text"] == "leaving now"
    assert message["from"] == "a"
    a_claims = next(s for s in coord.status(project)["sessions"] if s["name"] == "a")["claims"]
    assert a_claims == []
    got = coord.inbox(b["key"])
    assert [m["text"] for m in got] == ["leaving now"]
    with pytest.raises(coord.CoordError):
        coord.handoff(a["key"], "   ")


def test_status_hides_key_hashes_and_sorts_names(project):
    z = join(project, "zeta")
    a = join(project, "alpha")
    coord.claim(z["key"], ["src/z.py"], reason="z work")
    status = coord.status(project)
    assert status["project"] == z["project"]
    assert [s["name"] for s in status["sessions"]] == ["alpha", "zeta"]
    zeta = status["sessions"][1]
    assert zeta["id"] == z["id"]
    assert zeta["tool"] == "cli"
    assert zeta["claims"][0]["path"] == "src/z.py"
    assert zeta["claims"][0]["reason"] == "z work"
    text = json.dumps(status)
    assert a["key"] not in text
    assert z["key"] not in text
    for session in status["sessions"]:
        assert "key_hash" not in session
        for claim in session["claims"]:
            assert "key_hash" not in claim


def test_leave_removes_session_and_claims(project):
    a = join(project, "a")
    coord.claim(a["key"], ["src/a.py"])
    assert coord.leave(a["key"]) is None
    assert coord.status(project)["sessions"] == []
    with pytest.raises(coord.CoordError):
        coord.heartbeat(a["key"])
    b = join(project, "b")
    assert coord.claim(b["key"], ["src/a.py"])["claimed"] == ["src/a.py"]


def test_unknown_keys_raise(project):
    a = join(project, "a")
    for call in (
        lambda: coord.heartbeat("nope"),
        lambda: coord.leave("nope"),
        lambda: coord.claim("nope", ["x"]),
        lambda: coord.release("nope"),
        lambda: coord.send("nope", "all", "x"),
        lambda: coord.inbox("nope"),
        lambda: coord.handoff("nope", "x"),
        lambda: coord.check(project, ["x"], key="nope"),
    ):
        with pytest.raises(coord.CoordError, match="not known or has expired"):
            call()
    assert coord.status(project)["sessions"][0]["name"] == "a"
    assert a["name"] == "a"


def expected_key(folder: Path) -> str:
    text = folder.resolve().as_posix()
    return text.lower() if os.name == "nt" else text


@pytest.mark.skipif(os.name == "nt", reason="WSL paths resolve only on POSIX")
def test_project_key_wsl_drive():
    assert coord.project_key(Path("/mnt/c/Work/A/x")) == "c:/work/a/x"
    assert coord.project_key(Path("/mnt/D/Work")) == "d:/work"
    assert coord.project_key(Path("/mnt/c")) == "c:/"


def test_project_key_folder(tmp_path):
    folder = tmp_path / "MyProject"
    folder.mkdir()
    assert coord.project_key(folder) == expected_key(folder)
    assert coord.project_key(Path(str(folder) + os.sep)) == expected_key(folder)


@pytest.mark.skipif(os.name != "nt", reason="Windows drive paths resolve only on Windows")
def test_project_key_windows_drive():
    assert coord.project_key(Path(r"C:\Work\A\x")) == "c:/work/a/x"
    assert coord.project_key(Path("C:/")) == "c:/"


def test_project_root_finds_git_folder_file_and_falls_back(tmp_path):
    root = tmp_path / "gitfolder"
    (root / ".git").mkdir(parents=True)
    nested = root / "a" / "b"
    nested.mkdir(parents=True)
    assert coord.project_root(nested) == root.resolve()

    root2 = tmp_path / "gitfile"
    root2.mkdir()
    (root2 / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
    nested2 = root2 / "sub"
    nested2.mkdir()
    assert coord.project_root(nested2) == root2.resolve()

    plain = tmp_path / "plain" / "sub"
    plain.mkdir(parents=True)
    assert coord.project_root(plain) == plain.resolve()


def test_damaged_state_file_moved_aside(project):
    folder = coord.state_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    state = folder / "state.json"
    bad = folder / "state.json.bad"
    state.write_text("not json", encoding="utf-8")
    assert coord.status(project) == {"project": coord.project_key(project), "sessions": [], "paused": False}
    assert state.exists() and not bad.exists()   # looking never moves the file

    session = join(project, "a")
    assert coord.heartbeat(session["key"])["name"] == "a"
    assert bad.read_text(encoding="utf-8") == "not json"

    for damaged in ({"version": 1, "sessions": [], "claims": {}, "messages": []},
                    {"version": 1, "sessions": {"x": {"id": "x"}}, "claims": [{"session": "x"}], "messages": [{}]}):
        state.write_text(json.dumps(damaged), encoding="utf-8")
        assert coord.status(project)["sessions"] == []
        assert join(project, "a")["name"] == "a"


def test_unreadable_state_is_an_error_and_never_overwritten(project, monkeypatch):
    join(project, "a")
    state = coord.state_dir() / "state.json"
    before = state.read_bytes()
    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", lambda self: (_ for _ in ()).throw(PermissionError(13, "Permission denied")))
        with pytest.raises(coord.CoordError, match="could not read"):
            join(project, "b")
    assert state.read_bytes() == before
    assert [s["name"] for s in coord.status(project)["sessions"]] == ["a"]


def test_a_claim_keeps_its_session_for_as_long_as_it_lasts(project, clock):
    a = join(project, "a")
    coord.claim(a["key"], ["src"], minutes=60)
    clock[0] += 59 * 60
    assert coord.check(project, ["src/a.py"])[0]["held_by"] == "a"
    clock[0] += 2 * 60
    assert coord.status(project)["sessions"] == []


def test_any_write_counts_as_a_sign_of_life(project, clock):
    a = join(project, "a")
    for _ in range(3):
        clock[0] += coord.SESSION_TTL - 10
        coord.inbox(a["key"])
    assert coord.status(project)["sessions"][0]["seen"] == clock[0]


def test_a_reused_name_does_not_get_the_earlier_holders_messages(project):
    a = join(project, "a")
    b = join(project, "b")
    coord.send(a["key"], "b", "for the first b")
    coord.leave(b["key"])
    again = join(project, "b")
    assert coord.inbox(again["key"], unread_only=False) == []


def test_all_is_not_a_session_name(project):
    with pytest.raises(coord.CoordError, match="every session"):
        join(project, "all")


def test_terminal_escapes_are_taken_out(project):
    a = join(project, "a")
    b = join(project, "b")
    coord.claim(a["key"], ["src"], reason="line\none\x1b[2J")
    assert coord.check(project, ["src"])[0]["reason"] == "line one[2J"
    coord.send(a["key"], "b", "one\n\x1b]0;x\x07two")
    assert coord.inbox(b["key"])[0]["text"] == "one\n]0;xtwo"
    with pytest.raises(coord.CoordError, match="control characters"):
        coord.claim(a["key"], ["src/\x1b[2J"])


def test_one_path_outside_the_project_claims_nothing(project):
    a = join(project, "a")
    with pytest.raises(coord.CoordError, match="outside the project"):
        coord.claim(a["key"], ["src", "../escape.py"])
    assert coord.status(project)["sessions"][0]["claims"] == []


def test_only_the_key_hash_is_stored(project):
    a = join(project, "a")
    assert a["key"] not in (coord.state_dir() / "state.json").read_text(encoding="utf-8")


def test_lock_busy_raises_after_wait(project, monkeypatch):
    monkeypatch.setattr(coord, "LOCK_WAIT", 0.2)
    folder = coord.state_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with locks.file_lock(folder / "state.lock") as held:
        assert held
        started = time.monotonic()
        with pytest.raises(coord.CoordError, match="coord is busy"):
            coord.status(project)
        assert time.monotonic() - started >= 0.15


def test_sessions_joining_at_once_are_all_kept(project, monkeypatch):
    monkeypatch.setattr(coord, "LOCK_WAIT", 60)   # a loaded test machine must not make this flaky
    with ThreadPoolExecutor(8) as pool:
        names = [s["name"] for s in pool.map(lambda _: join(project), range(8))]
    assert sorted(names) == [f"cli-{n}" for n in range(1, 9)]
    assert len(coord.status(project)["sessions"]) == 8


@pytest.mark.skipif(os.name != "nt", reason="needs Windows drives")
def test_a_windows_server_understands_wsl_paths(project):
    wsl = Path("/mnt/" + project.drive[0].lower() + project.as_posix()[2:])
    a = coord.join(wsl, "a")
    assert a["project"] == coord.project_key(project)
    assert coord.claim(a["key"], [(wsl / "src" / "x.py").as_posix()])["claimed"] == ["src/x.py"]


def test_a_project_folder_must_be_absolute_and_a_path_not_endless(project):
    for folder in ("proj", "\\\\wsl.localhost\\Ubuntu\\home\\x" if os.name != "nt" else "proj/x"):
        with pytest.raises(coord.CoordError, match="not an absolute folder"):
            coord.join(Path(folder))
    with pytest.raises(coord.CoordError, match="up to 500"):
        coord.claim(join(project)["key"], ["x/" * 300 + "y"])


@pytest.mark.skipif(not Path("/mnt/c").is_dir(), reason="needs WSL")
def test_a_wsl_server_understands_windows_paths():
    assert coord.project_root(Path("C:\\no-such-folder\\x")) == Path("/mnt/c/no-such-folder/x")
    assert coord._relative(Path("/mnt/c/p"), "c:/p", "C:\\p\\Src\\x.py") == "src/x.py"
    assert coord._relative(Path("/mnt/c/p"), "c:/p", "Src\\x.py") == "src/x.py"
