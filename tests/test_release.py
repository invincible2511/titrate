"""tools/release.py sets the version files and the npm package page, so a release edits nothing by hand."""

import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import release  # noqa: E402

FILES = ["pyproject.toml", "npm/package.json", "CHANGELOG.md", "README.md", "npm/README.md"]
NOTES = "### Added\n\n- A thing. See [the page](https://example.org/).\n\n"


def test_the_repo_is_in_step():
    assert release.problems() == []


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in FILES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(release.ROOT / name, tmp_path / name)
    monkeypatch.setattr(release, "ROOT", tmp_path)
    return tmp_path


def set_state(repo, python, npm, unreleased=NOTES):
    release._write_all(release._version_texts(python, npm))
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    head, rest = text.split("## [Unreleased]\n", 1)
    rest = rest[rest.index("## ["):]
    (repo / "CHANGELOG.md").write_text(f"{head}## [Unreleased]\n\n{unreleased}{rest}", encoding="utf-8")


def test_cut_releases_the_dev_version(repo):
    set_state(repo, "8.1.0.dev0", "8.1.0")
    (repo / "npm/README.md").write_text("stale\n", encoding="utf-8")
    assert release.cut("2030-01-02") == "8.1.0"
    assert release.version() == "8.1.0" and release.npm_version() == "8.1.0"
    changelog = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [Unreleased]\n\n## [8.1.0] - 2030-01-02\n\n### Added\n\n- A thing." in changelog
    assert release.problems() == []


@pytest.mark.parametrize("python, npm, unreleased, why", [
    ("8.1.0", "8.1.0", NOTES, "not a dev version"),
    ("8.1.0.dev0", "8.0.0", NOTES, "npm/package.json has 8.0.0"),
    ("8.1.0.dev0", "8.1.0", "", "nothing under Unreleased"),
    ("8.1.0.dev0", "8.1.0", "### Added\n\n- A thing with no page.\n\n", "needs a link"),
])
def test_cut_refuses_and_changes_nothing(repo, python, npm, unreleased, why):
    set_state(repo, python, npm, unreleased)
    before = {name: (repo / name).read_bytes() for name in FILES}
    with pytest.raises(ValueError, match=why):
        release.cut("2030-01-02")
    assert {name: (repo / name).read_bytes() for name in FILES} == before


@pytest.mark.parametrize("name, old, new, why", [
    ("README.md", "## Features", "## Highlights", "Features section"),
    ("pyproject.toml", "build-backend", 'version = "1"\nbuild-backend', "pyproject.toml"),
])
def test_cut_that_fails_late_still_changes_nothing(repo, name, old, new, why):
    set_state(repo, "8.1.0.dev0", "8.1.0")
    (repo / name).write_text((repo / name).read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    before = {name: (repo / name).read_bytes() for name in FILES}
    with pytest.raises(ValueError, match=why):
        release.cut("2030-01-02")
    assert {name: (repo / name).read_bytes() for name in FILES} == before


def test_cut_refuses_a_date_that_is_not_one(repo):
    set_state(repo, "8.1.0.dev0", "8.1.0")
    with pytest.raises(ValueError, match="not a date"):
        release.cut("8.1.0")


def test_cut_refuses_a_version_already_in_the_changelog(repo):
    set_state(repo, "0.6.0.dev0", "0.6.0")
    with pytest.raises(ValueError, match="already has 0.6.0"):
        release.cut()


def test_start_opens_the_next_version(repo):
    set_state(repo, "8.1.0", "8.1.0")
    release.start("8.2.0")
    assert release.version() == "8.2.0.dev0" and release.npm_version() == "8.2.0"
    assert json.loads((repo / "npm/package.json").read_text(encoding="utf-8"))["name"] == "titrate-ai"


@pytest.mark.parametrize("current, new, why", [
    ("8.1.0.dev0", "8.2.0", "not released yet"),
    ("8.1.0", "8.1.0", "not after"),
    ("8.1.0", "8.0.9", "not after"),
    ("8.1.0", "8.2", "not a release version"),
])
def test_start_refuses(repo, current, new, why):
    set_state(repo, current, current.removesuffix(".dev0"))
    with pytest.raises(ValueError, match=why):
        release.start(new)


def test_the_npm_page_follows_the_readme(repo):
    readme = (repo / "README.md").read_text(encoding="utf-8")
    (repo / "README.md").write_text(readme.replace("- **Private**", "- **New**: a feature.\n- **Private**"),
                                    encoding="utf-8")
    assert "npm/README.md is out of date with README.md" in release.problems()
    assert "- **New**: a feature." in release.npm_readme()


def test_check_and_bad_arguments(repo, capsys):
    assert release.main(["check"]) == 0
    assert release.main(["start"]) == 2
    assert release.main(["start", "0.0.1"]) == 1
    assert "error:" in capsys.readouterr().err
