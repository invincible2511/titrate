"""What a cloned repository holds must not run, stall, reach the network or fake output."""

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from second_brain import namespaces, review, team

from titrate import config, coord, doctor, hooks, install, ladder, project, router

WIN = os.name == "nt"
windows = pytest.mark.skipif(not WIN, reason="only Windows looks there")


def program(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + (".exe" if WIN else ""))
    path.write_text("x", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_a_program_in_the_current_folder_is_never_found(tmp_path, monkeypatch):
    clone, real = tmp_path / "clone", program(tmp_path / "bin", "titrate")
    program(clone, "titrate")
    monkeypatch.chdir(clone)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", str(real.parent)]))
    assert os.path.samefile(router.which("titrate"), real)
    assert os.path.samefile(install.find_executable()[0], real)
    monkeypatch.setenv("PATH", os.pathsep.join(["", "."]))
    assert router.which("titrate") is None and install.find_executable()[0] is None


def test_git_is_run_by_its_full_path(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", "-b", "trunk", str(tmp_path)], check=True)
    ran, real = [], subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: ran.append(cmd[0]) or real(cmd, **kw))
    assert hooks._branch(str(tmp_path)) == "trunk"
    assert namespaces.project_key(tmp_path).startswith("path:")
    assert len(ran) >= 2 and all(os.path.isabs(c) for c in ran)


def test_a_cli_started_for_setup_does_not_look_in_the_current_folder(monkeypatch):
    seen = {}
    monkeypatch.setattr(install.subprocess, "run", lambda cmd, env, **kw: seen.update(env) or subprocess.CompletedProcess(cmd, 0, "", ""))
    install._run_mcp_cli({}, "add", ["claude"])
    assert seen["NoDefaultCurrentDirectoryInExePath"] == "1" and "PATH" in {k.upper() for k in seen}


@windows
def test_a_path_on_another_computer_is_refused(monkeypatch):
    pytest.importorskip("mcp")
    from titrate.mcp_server import build_server

    for path in (r"C:\work", r"\\?\C:\work", r"\\wsl.localhost\Ubuntu\home\me", r"\\wsl$\Ubuntu\home", ""):
        assert not router.network_path(path), path
    memory = SimpleNamespace(**dict.fromkeys(("search", "get", "recent", "status", "write"), lambda *a, **k: pytest.fail("looked")))
    server = build_server(memory=memory, coord=True)
    for name, args in (("memory_search", {"query": "x"}), ("memory_get", {"id": "x"}), ("memory_recent", {}), ("memory_status", {}),
                       ("memory_write", {"title": "x", "body": "x"}), ("coord_join", {})):
        for path in (r"\\evil\share\x", "//evil/share/x", r"\\?\UNC\evil\share", r"\??\UNC\evil\share"):
            with pytest.raises(Exception, match="on another computer"):
                asyncio.run(server.call_tool(name, {**args, "project_dir": path}))


@windows
def test_files_named_by_an_ai_tool_are_not_looked_for_on_another_computer(tmp_path, monkeypatch):
    real = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda p, *a: pytest.fail(f"asked {p}") if router.network_path(p) else real(p, *a))
    for name in ("//evil/share/x", r"\\?\UNC\evil\share\x"):
        with pytest.raises(coord.CoordError, match="outside the project"):
            coord._relative(tmp_path, coord.project_key(tmp_path), name)
        with pytest.raises(ladder.LadderError, match="outside the working folder"):
            ladder.shareable(name, tmp_path)


def test_memory_and_doctor_read_the_same_project_file(tmp_path):
    (tmp_path / "titrate.toml").write_text('[memory]\nnotes = "docs/notes"\n', encoding="utf-8")
    (tmp_path / "second-brain.toml").write_text('[memory]\nnotes = "docs/hidden"\n', encoding="utf-8")
    assert team.find(tmp_path).rel == "docs/notes" == doctor.project_report(tmp_path)["notes"]["folder"]


@pytest.mark.skipif(WIN, reason="Windows has no file modes")
def test_a_settings_file_made_by_a_command_is_private():
    config.change("coord", "enabled", True)
    assert config.settings_path().stat().st_mode & 0o077 == 0


def test_a_project_file_made_to_be_slow_is_not_parsed(tmp_path):
    path = tmp_path / "titrate.toml"
    path.write_text("a." * 7000 + "a = 1\n", encoding="utf-8")
    started = time.perf_counter()
    assert project.read_notes(path) is None and project.read_project(path) == {}
    assert time.perf_counter() - started < 0.5


def test_the_review_shows_no_escape_codes():
    item = {"id": "a\x1b]0;owned\x07", "title": "wombat\x1b[2J facts", "suggestion": "read it"}
    text = review.render({"days": 90, "measured_since": None, "fade_days": 0, "recall_noise": [item], "unused": [], "similar": [],
                          "superseded": [], "warnings": [], "ledger": {"days": 30, "pointers": 1, "tokens": 9, "opened": 0}})
    assert "wombat" in text and text.count("\n") > 5 and "\x1b" not in text and "\x07" not in text


def test_doctor_shows_no_escape_codes(tmp_path):
    (tmp_path / "titrate.toml").write_text('packs = ["teacher", "\\u001b[2Jx"]\n', encoding="utf-8")
    text = doctor.render(doctor.report(start=tmp_path))
    assert "[2Jx" in text and "\x1b" not in text


@pytest.mark.skipif(WIN, reason="Windows ignores file modes")
def test_a_rewritten_private_file_is_never_open_to_others(tmp_path, monkeypatch):
    path, modes, real = tmp_path / "settings.json", [], os.open
    path.write_text("{}", encoding="utf-8")
    path.chmod(0o600)
    monkeypatch.setattr(router.os, "open", lambda p, f, mode=0o777: modes.append(mode) or real(p, f, mode))
    router.write_atomic(path, json.dumps({"key": "secret"}))
    assert modes == [0o600] and path.stat().st_mode & 0o777 == 0o600
    router.write_atomic(tmp_path / "AGENTS.md", "x")   # a new file for the project keeps the usual mode
    assert (tmp_path / "AGENTS.md").stat().st_mode & 0o777 == 0o666 & ~_umask()


def _umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask
