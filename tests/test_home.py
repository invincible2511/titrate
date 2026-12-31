"""The home screen, and updating or removing the program however it was installed."""

import os
import sys

import pytest
from second_brain.program import update, way

from titrate import cli, config, home, install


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


def test_a_computer_that_is_not_connected_is_told_what_to_do(monkeypatch):
    monkeypatch.setattr("titrate.install.connectable", lambda _: ["Cursor"])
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
    monkeypatch.setattr(install, "__file__", str(tmp_path / "site-packages" / "titrate" / "install.py"))
    monkeypatch.setattr(sys, "prefix", str(own.parent))
    assert way(install.program())["kind"] == kind


def test_a_scoop_install_is_updated_by_scoop(monkeypatch, tmp_path):
    monkeypatch.setattr(install, "__file__", str(tmp_path / "site-packages" / "titrate" / "install.py"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "archive-v0" / "x"))
    monkeypatch.setattr(install, "lasting_command", lambda: "D:\\scoop\\shims\\titrate.cmd")
    assert way(install.program())["update"] == "scoop update titrate"


def test_a_missing_file_behind_a_menu_choice_is_one_line(monkeypatch, capsys):
    def gone(parser):
        raise FileNotFoundError("no skills here")

    monkeypatch.setattr("titrate.wizard.interactive", lambda: True)
    monkeypatch.setattr("titrate.home.is_set_up", lambda: True)
    monkeypatch.setattr(cli, "cmd_home", gone)
    assert cli.main([]) == 2 and capsys.readouterr().err == "titrate: no skills here\n"


def test_from_source_there_is_nothing_to_run(capsys):
    this = install.program()
    assert way(this)["kind"] == "source" and update(this, lambda: pytest.fail("asked")) == 0
    assert "git pull" in capsys.readouterr().out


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
