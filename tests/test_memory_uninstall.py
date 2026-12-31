import os
import re

import pytest
from second_brain.settings import GLOBAL, default_data_dir

from titrate import cli, config, install, wizard
from titrate.router import display_path

no_modes = pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="no POSIX file modes to enforce")


def notes_in(folder, count=2):
    for i in range(count):
        p = folder / "notes" / GLOBAL / f"n{i}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"# Note {i}\n", encoding="utf-8")
    return folder


@pytest.fixture
def default_notes():
    config.save_settings({"packs": ["teacher"], "memory": {"enabled": True}})
    return notes_in(default_data_dir())


def test_delete_data_keeps_the_notes_and_says_where(default_notes):
    report = install.uninstall(delete_data=True)
    assert not config.settings_path().exists()
    assert len(list((default_notes / "notes" / GLOBAL).glob("*.md"))) == 2
    assert "Deleted your Titrate settings and data" in report
    assert (f"Kept your 2 notes in {display_path(default_notes.resolve())}; delete that folder yourself if you no"
            " longer want them") in report


@pytest.mark.parametrize("mine", ["mine.txt", "my-own.db", "notes/other.lock"])
def test_a_notes_folder_without_notes_goes_with_the_data_unless_something_else_is_in_it(mine):
    config.save_settings({"memory": {"enabled": True}})
    folder = default_data_dir()
    (folder / "notes").mkdir(parents=True)
    for own in ("index.db", "index.db-wal", "usage.db", "writer.lock"):
        (folder / own).write_bytes(b"x")
    (folder / mine).write_text("keep me", encoding="utf-8")
    install.uninstall(delete_data=True)
    assert (folder / mine).exists()
    (folder / mine).unlink()
    assert not any("notes" in line for line in install.uninstall(delete_data=True)) and not config.config_dir().exists()


def test_an_index_that_is_still_in_use_is_reported(monkeypatch):
    config.save_settings({"memory": {"enabled": True}})
    default_data_dir().mkdir(parents=True)
    monkeypatch.setattr("second_brain.connect._remove_tree", lambda folder: [folder / "index.db"])
    assert any("Close your AI tools" in line for line in install.uninstall(delete_data=True))


def test_delete_notes_also_deletes_the_default_memory_folder(default_notes):
    report = install.uninstall(delete_data=True, delete_notes=True)
    assert not default_notes.exists() and not config.config_dir().exists()
    assert f"Deleted your 2 notes in {display_path(default_notes.resolve())}" in report


def test_forgotten_notes_are_counted_before_they_are_deleted(default_notes):
    gone = default_notes / "trash" / "1" / "old.md"
    gone.parent.mkdir(parents=True)
    gone.write_text("# Old\n", encoding="utf-8")
    assert any(line.startswith("Deleted your 3 notes") for line in install.uninstall(delete_data=True, delete_notes=True))


def test_notes_outside_titrates_folder_are_never_deleted(tmp_path):
    custom = notes_in(tmp_path / "my-notes", 3)
    config.save_settings({"memory": {"enabled": True, "data_dir": str(custom)}})
    report = install.uninstall(delete_data=True, delete_notes=True)
    assert len(list((custom / "notes" / GLOBAL).glob("*.md"))) == 3
    assert any(line.startswith(f"Did not delete your 3 notes in {display_path(custom.resolve())}: it is outside")
               for line in report)
    assert not config.settings_path().exists()


def test_unreadable_memory_settings_still_keep_the_default_folder(default_notes):
    config.settings_path().write_text("memory = [broken\n", encoding="utf-8")
    report = install.uninstall(delete_data=True)
    assert default_notes.exists() and any(line.startswith("Kept your 2 notes") for line in report)


@no_modes
def test_notes_that_cannot_be_deleted_are_reported(default_notes):
    locked = default_notes / "notes" / GLOBAL
    locked.chmod(0o500)
    try:
        report = install.uninstall(delete_data=True, delete_notes=True)
    finally:
        locked.chmod(0o755)
    # the files, then the folders that still hold them
    assert any(re.match(r"Could not delete [2-9] files or folders in .+, such as .+n[01]\.md$", line) for line in report)
    assert len(list(locked.glob("*.md"))) == 2


def test_cli_delete_data_with_yes_keeps_the_notes(default_notes, capsys):
    assert cli.main(["uninstall", "--delete-data", "--yes"]) == 0
    assert "Kept your 2 notes" in capsys.readouterr().out and default_notes.exists()
    assert cli.main(["uninstall", "--delete-data", "--delete-notes", "--yes"]) == 0
    assert "Deleted your 2 notes" in capsys.readouterr().out and not default_notes.exists()


def test_cli_delete_notes_needs_delete_data(default_notes, capsys):
    assert cli.main(["uninstall", "--keep-data", "--delete-notes"]) == 2
    assert "--delete-notes goes with --delete-data" in capsys.readouterr().err
    assert config.settings_path().exists() and default_notes.exists()


class Asker:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def select(self, message, choices, default=None):
        self.asked.append(message)
        return self.answers.pop(0)

    def confirm(self, message, default=True):
        self.asked.append((message, default))
        return self.answers.pop(0)


@pytest.mark.parametrize(("answers", "expected"), [(["delete", True, False], "delete"),
                                                   (["delete", True, True], "delete-notes"),
                                                   (["keep"], "keep")])
def test_the_wizard_asks_about_notes_separately_and_keeps_them_by_default(answers, expected):
    ask = Asker(*answers)
    assert wizard.choose_uninstall(ask, notes=(5, "~/notes")) == expected
    if expected != "keep":
        assert ask.asked[-1] == ("Also delete your 5 memory notes in ~/notes? This cannot be undone.", False)


def test_the_wizard_answer_reaches_uninstall(default_notes, monkeypatch, capsys):
    seen = {}

    def choose(ask=None, notes=None):
        seen["notes"] = notes
        return "delete"

    monkeypatch.setattr(wizard, "interactive", lambda: True)
    monkeypatch.setattr(wizard, "choose_uninstall", choose)
    assert cli.main(["uninstall"]) == 0
    assert seen["notes"] == (2, display_path(default_notes.resolve())) and default_notes.exists()
