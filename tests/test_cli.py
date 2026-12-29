import json
import sys

import pytest

from titrate import __version__, cli, skills


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"titrate {__version__}"


def test_no_command_prints_help(capsys):
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    commands = next(a for a in cli.build_parser()._actions if a.dest == "command")
    assert [n for n in (c.dest.split(" ")[0] for c in commands._choices_actions) if f"\n  {n} " not in out] == []   # each in a group


def test_list_shows_every_skill_once(capsys):
    assert cli.main(["list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    names = [r["name"] for r in rows]
    assert len(names) == len(set(names)) == len(skills.discover())
    assert {r["group"] for r in rows} == {r["id"] for r in skills.roles()} | {"curated"}


def test_list_filters_by_role(capsys):
    assert cli.main(["list", "--role", "teacher"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("teacher (")
    assert "curated (" not in out


def test_list_rejects_unknown_role(capsys):
    assert cli.main(["list", "--role", "astronaut"]) == 2
    assert "unknown role 'astronaut'" in capsys.readouterr().err


def write_skill(folder, name, description):
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n# T\n", encoding="utf-8")


def test_discover_orders_roles_then_curated(tmp_path):
    (tmp_path / "skills").mkdir()
    (tmp_path / "skills" / "roles.yml").write_text("- id: b-role\n- id: a-role\n", encoding="utf-8")
    write_skill(tmp_path / "skills" / "b-role" / "one", "one", "First. More.")
    write_skill(tmp_path / "skills" / "a-role" / "two", "two", "Second.")
    write_skill(tmp_path / "curated" / "zed", "zed", "Zed.")
    write_skill(tmp_path / "curated" / "share-alike" / "alpha", "alpha", "Alpha.")
    found = skills.discover(tmp_path)
    assert [(s.group, s.name) for s in found] == [
        ("b-role", "one"), ("a-role", "two"), ("curated", "alpha"), ("curated", "zed"),
    ]
    assert found[0].summary == "First."


def test_content_root_prefers_bundled_copy(tmp_path, monkeypatch):
    package = tmp_path / "titrate"
    (package / "_content" / "skills").mkdir(parents=True)
    monkeypatch.setattr(skills, "__file__", str(package / "skills.py"))
    root = skills.content_root()
    assert (root.parent.name, root.name) == ("titrate", "_content")
    assert (root / "skills").is_dir()


def test_missing_skills_give_a_clear_error_not_a_traceback(capsys, monkeypatch):
    def missing():
        raise FileNotFoundError("Titrate skills not found.")

    monkeypatch.setattr(cli, "discover", missing)
    assert cli.main(["list"]) == 2
    assert capsys.readouterr().err.strip() == "titrate: Titrate skills not found."


def test_the_windows_program_is_not_kept_open_as_an_archive(monkeypatch, capsys):
    monkeypatch.setattr(sys, "path", ["C:/bin/titrate.exe", *sys.path])
    assert cli.main(["list", "--json"]) == 0 and "C:/bin/titrate.exe" not in sys.path
