"""Titrate's own files must never carry hidden characters, real home folder paths or private blocked terms.

Reuses the checker from the pinned ai-skills-library submodule, so both repositories apply the same rules. Blocked
terms come from the BLOCKED_TERMS environment variable (a CI secret) or a gitignored .blocked-terms file here.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
LIBRARY_TOOLS = REPO / "library" / "tools"


@pytest.fixture
def validate(monkeypatch):
    if not (LIBRARY_TOOLS / "validate.py").is_file():
        pytest.skip("library submodule not checked out")
    monkeypatch.syspath_prepend(str(LIBRARY_TOOLS))
    import validate as module

    yield module
    sys.modules.pop("validate", None)
    sys.modules.pop("library", None)


def own_tracked_files():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    return [name for name in out.split("\0") if name and name != "library"]


def test_no_hidden_characters_home_paths_or_blocked_terms(validate, monkeypatch):
    monkeypatch.setattr(validate, "ROOT", REPO)
    monkeypatch.setattr(validate, "tracked_files", own_tracked_files)
    report = validate.Report()
    checked = validate.check_tracked_files(report, validate.blocked_terms())
    assert checked > 0
    assert report.errors == []
