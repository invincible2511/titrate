"""The release workflow moves the plugin to a new version with tools/bump_plugin.py."""

import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import bump_plugin  # noqa: E402


@pytest.fixture
def copy(tmp_path, monkeypatch):
    """The plugin files and the docs page, copied, so the real ones are never touched."""
    targets = {}
    for path, pattern in bump_plugin.TARGETS.items():
        dest = tmp_path / path.relative_to(bump_plugin.ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, dest)
        targets[dest] = pattern
    monkeypatch.setattr(bump_plugin, "ROOT", tmp_path)
    monkeypatch.setattr(bump_plugin, "TARGETS", targets)
    return targets


def test_every_pin_moves_and_nothing_else_changes(copy):
    before = {p: p.read_text(encoding="utf-8") for p in copy}
    assert sorted(bump_plugin.bump("9.8.7")) == sorted(copy)
    for path, text in before.items():
        after = path.read_text(encoding="utf-8")
        assert "9.8.7" in after
        assert re.sub(r"\d+\.\d+\.\d+", "X", after) == re.sub(r"\d+\.\d+\.\d+", "X", text)


def test_a_second_run_changes_nothing(copy):
    bump_plugin.bump("9.8.7")
    assert bump_plugin.bump("9.8.7") == []


@pytest.mark.parametrize("version", ["0.6.0.dev0", "v0.6.0", "0.6", ""])
def test_only_release_versions_are_accepted(copy, version):
    with pytest.raises(ValueError):
        bump_plugin.bump(version)


def test_a_missing_pin_is_an_error_and_nothing_is_written(copy):
    last = list(copy)[-1]
    last.write_text("no pin here", encoding="utf-8")
    before = {p: p.read_text(encoding="utf-8") for p in copy}
    with pytest.raises(ValueError, match="no version pin"):
        bump_plugin.bump("9.8.7")
    assert {p: p.read_text(encoding="utf-8") for p in copy} == before
