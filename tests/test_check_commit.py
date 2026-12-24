"""The opt-in commit message check."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import check_commit  # noqa: E402

ZERO_WIDTH, RIGHT_TO_LEFT = chr(0x200B), chr(0x202E)   # written as code points, so they stay visible here
SCISSORS = "# ------------------------ >8 ------------------------"


@pytest.mark.parametrize("message", [
    "feat: connect Codex through its own MCP commands",
    "fix(install): save a pack choice alone, even through uvx\n\nWith --no-hook and --no-mcp nothing is needed.",
    "feat!: ship 100 sharper skills",
    "docs: a standard README\n# Please enter the commit message for your changes.\n",
    "Merge branch 'next'",
    'Revert "feat: something"',
    'Reapply "feat: something"',
    "fixup! fix: typo",
    "fix(build_index): escape titles",
    "docs(ci,docs): tidy",
    f"feat: x\n{SCISSORS}\n+a zero{ZERO_WIDTH}width space in the diff that git -v shows\n",
    "\n\nfix: leading blank lines are ignored\n\nbody",
])
def test_good_and_git_written_messages_pass(message):
    assert check_commit.problems(message) == []


@pytest.mark.parametrize(("message", "problem"), [
    ("Added a thing", "type(scope): summary"),
    ("feature: add a thing", "type(scope): summary"),
    ("feat:no space", "type(scope): summary"),
    ("feat(): empty scope", "type(scope): summary"),
    ("feat: " + "word " * 20, "keep it to 72"),
    ("fix: a bug.", "full stop"),
    ("fix: a bug\nmore text right away", "blank line"),
    (f"fix: a bug{ZERO_WIDTH}", "hidden characters"),
    (f"fix: a bug\n\nbody with {RIGHT_TO_LEFT} reversed text", "hidden characters"),
])
def test_bad_messages_say_what_to_change(message, problem):
    assert any(problem in p for p in check_commit.problems(message))


def test_the_command_reads_the_message_file(tmp_path, capsys):
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.write_text("feat: a thing\n", encoding="utf-8")
    bad.write_text("a thing\n", encoding="utf-8")
    assert check_commit.main([str(good)]) == 0
    assert check_commit.main([str(bad)]) == 1 and "commit message:" in capsys.readouterr().err
