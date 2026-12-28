"""The start of the `titrate` command: hooks take the short way, everything else the full command line."""

import io
import json
import subprocess
import sys

import pytest

from titrate import __main__, cli, hooks, quick


@pytest.mark.parametrize(("argv", "event"), [(["hook", "claude-code"], None), (["hook", "claude-code", "guard"], "guard"),
                                             (["hook", "claude-code", "guard", "extra"], "guard"),
                                             (["hook", "claude-code", "--new"], "--new")])
def test_hooks_skip_the_command_line(monkeypatch, argv, event):
    seen = []
    monkeypatch.setattr(sys, "argv", ["titrate", *argv])
    monkeypatch.setattr(hooks, "run", lambda e: seen.append(e) or 0)
    monkeypatch.setattr(quick, "run", lambda: seen.append(None) or 0)
    monkeypatch.setattr(cli, "main", lambda: pytest.fail("the full command line was loaded"))
    assert __main__.main() == 0 and seen == [event]


@pytest.mark.parametrize("argv", [["route", "x"], ["hook"], ["hook", "claude-code", "--help"], ["hook", "other"],
                                  ["hook", "claude-code", "guard", "-h"], []])
def test_everything_else_takes_the_command_line(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["titrate", *argv])
    monkeypatch.setattr(cli, "main", lambda: 7)
    assert __main__.main() == 7


def test_the_prompt_hook_does_not_load_the_parser():
    code = ("import io, sys; sys.argv = ['titrate', 'hook', 'claude-code']; sys.stdin = io.StringIO('{}');"
            "from titrate.__main__ import main; code = main();"
            "print([m for m in ('argparse', 'yaml', 'subprocess', 'sqlite3', 'titrate.cli') if m in sys.modules], code)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.stdout.strip() == "[] 0", done.stderr


@pytest.mark.parametrize("event", [None, "precompact", "guard", "coord", "gate", "from-a-newer-release", "--new"])
def test_a_hook_never_fails_on_bad_input(monkeypatch, capsys, event):
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    assert hooks.run(event) == 0
    if event != "precompact":   # which always says what to keep
        assert capsys.readouterr().out == ""


def test_module_and_command_are_the_same():
    done = subprocess.run([sys.executable, "-m", "titrate", "route", "--json", "write a job description for a warehouse manager"],
                          capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0 and "writing-job-descriptions" in json.dumps(json.loads(done.stdout))
