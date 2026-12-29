"""The home screen, and updating or removing the program however it was installed."""

import os
import shutil
import sys

import pytest

from titrate import cli, config, home, program


class Picks:
    def __init__(self, *answers):
        self.answers, self.defaults = list(answers), []

    def select(self, message, choices, default=None):
        self.defaults.append(default)
        answer = self.answers.pop(0)
        if answer is KeyboardInterrupt:
            raise answer
        assert answer in [value for _, value in choices]
        return answer

    def text(self, message):
        return self.answers.pop(0)


def test_the_screen_says_how_things_stand(monkeypatch):
    monkeypatch.setattr(home, "_tools", lambda: ["Claude Code", "Cursor"])
    config.save_settings({"memory": {"enabled": True}, "coord": {"enabled": True}})
    lines = []
    home.show(lines.append)
    text = "\n".join(lines)
    for said in ("Connected to Claude Code, Cursor", "ready", "0 AI sessions at work in this folder"):
        assert said in text
    assert [line.split()[-1] for line in lines if "Memory" in line or "Overload" in line] == ["on", "off"]


def test_a_computer_that_is_not_connected_is_told_what_to_do():
    lines = []
    home.show(lines.append)
    assert "Not connected to an AI tool yet. Choose Change setup." in "\n".join(lines)


def test_tools_are_named_once(monkeypatch):
    monkeypatch.setattr("titrate.doctor.detect_connections", lambda _: {
        "Claude Code hook": True, "Claude Code coord hooks": True, "Claude Code MCP": True, "VS Code (Copilot) MCP": True, "Cursor MCP": False})
    assert home._tools() == ["Claude Code", "VS Code"]


def test_the_menu_comes_back_until_quit():
    done = []
    commands = {name: lambda *words, name=name: done.append((name, *words)) for name in ("dashboard", "find", "setup", "doctor", "update")}
    picks = Picks("find", "plan my week", "doctor", "quit")
    assert home.run(commands, picks, out=lambda _: None) == 0
    assert done == [("find", "plan my week"), ("doctor",)] and picks.defaults == [None, "find", "doctor"]
    assert home.run(commands, Picks(KeyboardInterrupt), out=lambda _: None) == 0
    assert home.run(commands, Picks("update"), out=lambda _: None) == 0 and done[-1] == ("update",)


def test_titrate_alone_opens_setup_once_and_then_the_home_screen(monkeypatch):
    opened = []
    monkeypatch.setattr("titrate.wizard.interactive", lambda: True)
    monkeypatch.setattr(cli, "cmd_setup", lambda args: opened.append("setup") or 0)
    monkeypatch.setattr(cli, "cmd_home", lambda parser: opened.append("home") or 0)
    monkeypatch.setattr("titrate.doctor.detect_connections", lambda _: {})
    cli.main([])
    config.save_manifest({"changes": [{"kind": "hook"}]})
    cli.main([])
    assert opened == ["setup", "home"]


@pytest.mark.parametrize("command, kind", [
    ("D:\\scoop\\shims\\titrate.cmd", "scoop"), ("/opt/homebrew/bin/titrate", "homebrew"),
    ("/opt/linuxbrew/.linuxbrew/bin/titrate", "homebrew"), ("D:\\Roaming\\npm\\titrate.cmd", "npm"),
    ("/usr/lib/node_modules/.bin/titrate", "npm"), ("", "uvx")])
def test_a_launcher_is_known_by_where_its_command_lies(monkeypatch, tmp_path, command, kind):
    monkeypatch.setattr(program, "__file__", str(tmp_path / "site-packages" / "titrate" / "program.py"))
    monkeypatch.setattr(program.sys, "prefix", str(tmp_path / "archive-v0" / "x"))
    monkeypatch.setattr(program, "lasting_command", lambda: command)
    assert program.way()["kind"] == kind


@pytest.mark.parametrize("target, kind", [("Cellar/titrate/0.11.0/bin/titrate", "homebrew"),
                                          ("lib/node_modules/titrate-ai/bin/titrate.js", "npm")])
def test_a_launcher_is_known_by_what_its_link_points_to_behind_the_copy_of_uvx(monkeypatch, tmp_path, target, kind):
    command = "titrate.exe" if os.name == "nt" else "titrate"
    real, own, link = tmp_path / target, tmp_path / "archive-v0" / "x" / "bin", tmp_path / "bin"
    for folder in (real.parent, own, link):
        folder.mkdir(parents=True, exist_ok=True)
    for file in (real, own / command):
        file.touch()
        file.chmod(0o755)
    try:
        (link / command).symlink_to(real)
    except OSError:
        pytest.skip("links need a right this account does not have")
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (own, link))))
    monkeypatch.setattr(program, "__file__", str(tmp_path / "site-packages" / "titrate" / "program.py"))
    monkeypatch.setattr(program.sys, "prefix", str(own.parent))
    assert program.way()["kind"] == kind


@pytest.mark.parametrize("beside, kind", [("../apps/titrate", "scoop"), ("node_modules/titrate-ai", "npm")])
def test_a_launcher_in_a_folder_of_any_name_is_known_by_what_lies_beside_it(monkeypatch, tmp_path, beside, kind):
    (tmp_path / "shims" / beside).resolve().mkdir(parents=True)
    monkeypatch.setattr(program, "__file__", str(tmp_path / "site-packages" / "titrate" / "program.py"))
    monkeypatch.setattr(program.sys, "prefix", str(tmp_path / "archive-v0" / "x"))
    monkeypatch.setattr(program, "lasting_command", lambda: str(tmp_path / "shims" / "titrate.cmd"))
    assert program.way()["kind"] == kind


def test_a_missing_file_behind_a_menu_choice_is_one_line(monkeypatch, capsys):
    def gone(parser):
        raise FileNotFoundError("no skills here")

    monkeypatch.setattr("titrate.wizard.interactive", lambda: True)
    monkeypatch.setattr("titrate.home.is_set_up", lambda: True)
    monkeypatch.setattr(cli, "cmd_home", gone)
    assert cli.main([]) == 2 and capsys.readouterr().err == "titrate: no skills here\n"


@pytest.mark.parametrize("receipt, kind", [("uv-receipt.toml", "uv"), ("pipx_metadata.json", "pipx"), ("", "pip")])
def test_an_environment_is_known_by_its_receipt(monkeypatch, tmp_path, receipt, kind):
    monkeypatch.setattr(program, "__file__", str(tmp_path / "site-packages" / "titrate" / "program.py"))
    monkeypatch.setattr(program.sys, "prefix", str(tmp_path))
    if receipt:
        (tmp_path / receipt).touch()
    assert program.way()["kind"] == kind


@pytest.fixture
def updates(monkeypatch):
    def play(code: int, after: str):
        ran = []
        monkeypatch.setattr(program, "way", lambda: {"kind": "uv", "update": "uv tool upgrade titrate-ai", "remove": ""})
        monkeypatch.setattr("titrate.__version__", "1.0.0", raising=False)
        monkeypatch.setattr(program, "_run", lambda command: ran.append(command) or code)
        monkeypatch.setattr(program, "_installed", lambda: after)
        return ran

    return play


def test_update_asks_and_says_what_came_of_it(updates, capsys):
    ran = updates(0, "1.1.0")
    assert program.update(lambda: False) == 1 and ran == []
    assert program.update(lambda: True) == 0 and ran == ["uv tool upgrade titrate-ai"]
    assert "updated to 1.1.0" in capsys.readouterr().out
    updates(0, "1.0.0")
    assert program.update(lambda: True) == 0 and "newest version, 1.0.0" in capsys.readouterr().out


def test_an_update_that_failed_is_never_called_done(updates, capsys):
    updates(2, "1.1.0")   # uv can fail to remove the old files after it has put the new ones in place
    assert program.update(lambda: True) == 2
    said = capsys.readouterr()
    assert "did not finish" in said.err and "Close your AI tools" in said.err and "updated to" not in said.out


@pytest.mark.skipif(os.name != "nt", reason="only Windows holds a program that runs in place")
@pytest.mark.parametrize("replaced", [True, False])
def test_the_running_program_makes_room_and_comes_back_if_nothing_replaced_it(monkeypatch, tmp_path, replaced):
    exe, gone = tmp_path / "titrate.exe", tmp_path / "gone.exe"
    shutil.copy(sys._base_executable, exe)
    (tmp_path / "uv-receipt.toml").write_text(
        f"[tool]\nentrypoints = [{{ install-path = '{exe}' }}, {{ install-path = '{gone}' }}]\n", encoding="utf-8")
    monkeypatch.setattr(program.sys, "prefix", str(tmp_path))
    before = exe.stat().st_size
    with program._out_of_the_way("uv"):
        assert not exe.exists()
        if replaced:
            exe.write_text("new")
    assert exe.stat().st_size == (3 if replaced else before) and not gone.exists()


def test_an_unreadable_receipt_does_not_stop_an_update(monkeypatch, tmp_path):
    (tmp_path / "uv-receipt.toml").write_text("[tool", encoding="utf-8")
    monkeypatch.setattr(program.sys, "prefix", str(tmp_path))
    with program._out_of_the_way("uv"):
        pass


def test_from_source_there_is_nothing_to_run(capsys):
    assert program.way()["kind"] == "source" and program.update(lambda: pytest.fail("asked")) == 0
    assert "git pull" in capsys.readouterr().out


def test_a_path_with_spaces_stays_in_one_piece(monkeypatch):
    ran = []
    monkeypatch.setattr(program, "which", lambda name: name)
    monkeypatch.setattr(program.subprocess, "run", lambda args, **_: ran.append(args) or type("Done", (), {"returncode": 0}))
    assert program._run(program_command := f'"{sys.executable}" -m pip --version') == 0
    assert ran[0][1:] == ["-m", "pip", "--version"] and ran[0][0] == sys.executable, program_command


def test_the_recommended_install_turns_the_usual_parts_on(monkeypatch, capsys):
    seen = {}
    monkeypatch.setattr("titrate.install.find_executable", lambda: ("/x/titrate", ""))
    monkeypatch.setattr("titrate.install.plan", lambda home, **kw: seen.update(kw) or [])
    assert cli.main(["install", "--recommended", "--dry-run"]) == 0
    assert seen["memory"] is True and seen["features"] == ("coord", "gate") and seen["hook"] and seen["mcp"]


def test_the_cost_that_setup_names_is_the_real_one():
    pytest.importorskip("mcp")
    from titrate.doctor import mcp_tokens
    from titrate.install import RECOMMENDED_TOKENS

    assert abs(mcp_tokens(memory=True, coord=True) - RECOMMENDED_TOKENS) <= 100
