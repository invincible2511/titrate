"""The compaction hook tells Claude Code's summary what to keep, and never blocks compaction."""

import io
import json
import subprocess

import pytest

from titrate import cli, doctor, hooks


def test_the_instructions_name_the_folder_and_branch(tmp_path):
    if subprocess.run(["git", "--version"], capture_output=True).returncode:
        pytest.skip("git not available")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, stdin=subprocess.DEVNULL)
    subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "-b", "work"], check=True, stdin=subprocess.DEVNULL)
    out = hooks.precompact(json.dumps({"hook_event_name": "PreCompact", "trigger": "auto", "cwd": str(tmp_path)}))
    assert out.startswith(hooks.KEEP)
    assert f"- folder: {tmp_path}" in out and "- git branch: work" in out
    assert len(out) <= hooks.KEEP_CHARS


@pytest.mark.parametrize("stdin", ["", "not json", "[1, 2]", '{"cwd": 5}'])
def test_bad_input_still_gives_the_instructions(stdin):
    assert hooks.precompact(stdin).startswith(hooks.KEEP)


def test_a_deleted_working_folder_still_gives_the_instructions(monkeypatch):
    monkeypatch.setattr(hooks.os, "getcwd", lambda: (_ for _ in ()).throw(FileNotFoundError()))
    assert hooks.precompact("{}") == hooks.KEEP


def test_an_event_from_a_newer_release_does_nothing_and_exits_0(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("{}"))
    assert cli.main(["hook", "claude-code", "sessionstart"]) == 0
    assert capsys.readouterr().out == ""


def test_a_folder_outside_git_has_no_branch(tmp_path):
    out = hooks.precompact(json.dumps({"cwd": str(tmp_path)}))
    assert "git branch" not in out


def test_the_command_prints_plain_text_and_exits_0(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(tmp_path)})))
    assert cli.main(["hook", "claude-code", "precompact"]) == 0
    assert capsys.readouterr().out.startswith(hooks.KEEP)


def test_doctor_counts_its_cost_and_sees_it_connected(tmp_path):
    assert 100 < doctor.compact_tokens() < 400
    settings = {"hooks": {"PreCompact": [{"hooks": [{"command": "/x/titrate", "args": ["hook", "claude-code", "precompact"]}]}]}}
    assert doctor._mentions_titrate(settings, "hook:precompact")
    assert not doctor._mentions_titrate(settings, "hook")


@pytest.mark.parametrize("text, router, compaction", [
    ('{"hooks": {"PreCompact": [{"hooks": [{"command": "titrate hook claude-code precompact"}]}]}}', False, True),
    ('{"hooks": {"UserPromptSubmit": [{"hooks": [{"command": "uvx titrate hook claude-code"}]}]}}', True, False),
    ('{ // mine\n "hooks": {"PreCompact": [{"hooks": [{"args": ["hook", "claude-code", "precompact"]}]}]}}', False, True),
    ('{ // mine\n "hooks": {"UserPromptSubmit": [{"hooks": [{"args": ["hook", "claude-code"]}]}]}}', True, False),
    ('{ // mine\n "hooks": {"x": "titrate hook claude-code precompact"}}', False, True),
])
def test_doctor_tells_the_two_hooks_apart_in_every_form(tmp_path, monkeypatch, text, router, compaction):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text(text, encoding="utf-8")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    found = doctor.detect_connections(home)
    assert (found["Claude Code hook"], found["Claude Code compaction hook"]) == (router, compaction)
