"""Your own skills and agents: made from a template, found by the router and MCP, installed, and never deleted."""

import json

import pytest

from titrate import agents, catalog, cli, config, doctor, install, new, router, skills

EXE = "/opt/titrate/bin/titrate"
WHAT = "Writes release notes from a list of merged changes. Use when asked for release notes or a changelog entry."


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "appconfig"))
    for var in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "cache"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(install.Path, "home", lambda: home)
    return home


def test_a_new_skill_is_found_routed_and_readable(home, tmp_path):
    files = new.create("skill", "writing-release-notes", WHAT)
    assert [p.name for p in files] == ["SKILL.md", "triggers.yml"]
    assert files[0].parent == skills.mine_dir() / "skills" / "writing-release-notes"
    found = {s.name: s for s in skills.discover()}
    assert found["writing-release-notes"].group == skills.MINE
    assert "writing-release-notes" not in {s.name for s in skills.discover(mine=False)}
    index = router.load_index(cache=tmp_path / "rc", packs=["teacher"])   # every pack choice includes your own
    hits = router.candidates(index, "write the release notes for these merged changes", 3)
    assert hits[0].name == "writing-release-notes"
    assert "# Writing release notes" in catalog.Catalog().read("writing-release-notes")


def test_names_and_descriptions_are_checked(home):
    for name, description, message in [("Bad Name", WHAT, "not a usable name"), ("x" * 65, WHAT, "not a usable name"),
                                       ("fine-name", "  ", "describe what it does"),
                                       ("reviewing-code-changes", WHAT, "already a skill called")]:
        with pytest.raises(new.NewError, match=message):
            new.create("skill", name, description)
    new.create("skill", "fine-name", WHAT)
    with pytest.raises(new.NewError, match="already a skill called"):
        new.create("skill", "fine-name", WHAT)


def test_a_new_agent_installs_like_the_library_ones(home, capsys):
    assert cli.main(["new", "agent", "release-checker", 'Checks a release: "tags", notes and versions.']) == 0
    assert "titrate install --no-hook --no-mcp --agents release-checker" in capsys.readouterr().out
    mine = {a.name: a for a in agents.discover()}["release-checker"]
    assert mine.tools == ["read", "search"] and mine.description == 'Checks a release: "tags", notes and versions.'
    assert cli.main(["install", "--exe", EXE, "--yes", "--no-hook", "--no-mcp", "--agents", "release-checker"]) == 0
    written = (home / ".claude" / "agents" / "release-checker.md").read_text(encoding="utf-8")
    assert written.startswith("---\nname: release-checker\n") and "tools: Read, Grep, Glob" in written


def test_doctor_names_what_it_leaves_out(home):
    broken = skills.mine_dir() / "skills" / "half-done"
    broken.mkdir(parents=True)
    (broken / "SKILL.md").write_text("---\nname: other-name\ndescription: x\n---\n", encoding="utf-8")
    data = doctor.report(home)
    assert data["own_files_not_used"][0]["reason"].startswith("its name must match its folder name")
    assert "Not using your" in doctor.render(data)
    assert "other-name" not in {s.name for s in skills.discover()}


def test_uninstall_never_deletes_your_own(home):
    new.create("skill", "writing-release-notes", WHAT)
    config.save_settings({"hook": True})
    report = install.uninstall(delete_data=True, delete_notes=True)
    assert (skills.mine_dir() / "skills" / "writing-release-notes" / "SKILL.md").is_file()
    assert not config.settings_path().exists()
    assert any("Kept your own skills and agents" in line for line in report)


def test_the_command_reports_problems(home, capsys):
    assert cli.main(["new", "skill", "Nope", WHAT]) == 2
    assert "not a usable name" in capsys.readouterr().err
    assert cli.main(["new", "skill", "writing-release-notes", WHAT]) == 0
    out = capsys.readouterr().out
    assert "Created" in out and 'titrate route "a request that needs writing-release-notes"' in out
    assert json.loads(json.dumps(out))   # plain text, no stray control characters


def test_the_mcp_catalog_sees_a_skill_added_while_it_runs(home):
    running = catalog.Catalog()
    assert "writing-release-notes" not in running.skills
    new.create("skill", "writing-release-notes", WHAT)
    assert running.find("write the release notes for these merged changes")[0]["name"] == "writing-release-notes"
    assert "# Writing release notes" in running.read("writing-release-notes")
    assert "writing-release-notes" not in catalog.Catalog(skills.content_root()).skills   # a given library stays itself


def test_names_yaml_could_misread_and_odd_descriptions_are_refused(home):
    for name in ("123", "2024-01-01", "-x"):
        with pytest.raises(new.NewError, match="not a usable name"):
            new.create("skill", name, WHAT)
    with pytest.raises(new.NewError, match="cannot be shown"):
        new.create("skill", "fine-name", "Writes notes" + chr(0x80))
    new.create("agent", "yes", WHAT)   # quoted in the file, so YAML keeps it a name
    new.create("skill", "null", WHAT)
    assert "yes" in {a.name for a in agents.discover()} and "null" in {s.name for s in skills.discover()}


def test_unknown_agent_tools_and_mine_as_a_pack(home, capsys):
    bad = skills.mine_dir() / "agents" / "helper.md"
    bad.parent.mkdir(parents=True)
    bad.write_text('---\nname: helper\ndescription: "Helps."\ntools: [Read, Bash]\n---\nBody\n', encoding="utf-8")
    assert "helper" not in {a.name for a in agents.discover()}
    assert any("unknown tool Read" in why for _, why in agents.mine_problems())
    from titrate import wizard

    new.create("skill", "writing-release-notes", WHAT)
    assert skills.MINE not in {value for _, value in wizard.pack_choices()}
    assert cli.main(["list", "--role", "mine"]) == 0
    assert "writing-release-notes" in capsys.readouterr().out
