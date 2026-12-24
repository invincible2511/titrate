import json
import os
import time

import pytest

from titrate import catalog, cli, config, doctor, hooks, project

EMAIL = "I need to write a firm but polite email to my landlord about the broken heating"
RUBRIC = "write a marking rubric for my year 9 persuasive essay task"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    folder = tmp_path / "repo"
    folder.mkdir()
    monkeypatch.chdir(folder)
    return folder


def write(path, text, newline="\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline=newline)


def snapshot(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def sync(capsys, *args):
    code = cli.main(["sync", *args])
    return code, capsys.readouterr().out


# Finding the file and choosing packs

def test_the_nearest_project_file_wins(repo):
    write(repo / "titrate.toml", 'packs = ["teacher"]\n')
    write(repo / "sub" / "titrate.toml", 'packs = ["student"]\n')
    (repo / "sub" / "deep").mkdir()
    assert project.find_project(repo / "sub" / "deep") == (repo / "sub" / "titrate.toml").resolve()
    assert project.find_project(repo) == (repo / "titrate.toml").resolve()


def test_no_project_file_is_none(repo):
    assert project.find_project(repo) is None


def test_the_users_own_settings_file_is_never_a_project_file():
    config.save_settings({"packs": ["teacher"]})
    inside = config.settings_path().parent / "sub"
    inside.mkdir()
    assert project.find_project(inside) is None
    assert project.effective_packs(inside) == ["teacher"]


def test_project_packs_beat_user_packs_which_beat_every_skill(repo):
    assert project.effective_packs(repo) is None
    config.save_settings({"packs": ["student"]})
    assert project.effective_packs(repo) == ["student"]
    write(repo / "titrate.toml", 'packs = ["teacher", "curated", "teacher"]\n')
    assert project.effective_packs(repo / "missing" / "folder") == ["teacher", "curated"]


@pytest.mark.parametrize("text", [
    "packs = [",                                   # not TOML
    'packs = "teacher"\nrules = "agents"\n',       # wrong types
    'packs = ["astronaut", "../../etc", 3]\n',     # nothing known
    "packs = " + "[" * 5000 + "]" * 5000 + "\n",   # deeply nested
    'packs = ["teacher"]\n# ' + "x" * project.MAX_BYTES,
])
def test_a_broken_or_hostile_project_file_counts_as_none(repo, text):
    config.save_settings({"packs": ["student"]})
    write(repo / "titrate.toml", text)
    assert project.read_project(repo / "titrate.toml").get("packs") is None
    assert project.effective_packs(repo) == ["student"]


def test_unknown_ids_and_keys_are_dropped(repo):
    write(repo / "titrate.toml", 'run = "rm -rf /"\npacks = ["teacher", "astronaut", {a = 1}, "../skills"]\n'
                                 'rules = ["cursor", "evil", 1, "agents"]\n')
    settings, dropped = project.parse_project((repo / "titrate.toml").read_text(encoding="utf-8"))
    assert settings == {"packs": ["teacher"], "rules": ["agents", "cursor"]}
    assert set(dropped) == {"astronaut", "{'a': 1}", "../skills", "evil", "1"}


def test_a_huge_list_of_ids_stays_cheap_on_every_prompt(repo, monkeypatch):
    ids = ", ".join(f'"p{i}"' for i in range(3500))
    write(repo / "titrate.toml", f'packs = ["teacher", {ids}]\nrules = [{ids}]\n')
    calls = []
    real = project.os.listdir
    monkeypatch.setattr(project.os, "listdir", lambda folder: calls.append(folder) or real(folder))
    started = time.perf_counter()
    assert project.effective_packs(repo) == ["teacher"]
    assert time.perf_counter() - started < 0.2
    assert len(calls) == 1


def test_a_file_that_is_not_utf8_counts_as_none(repo):
    (repo / "titrate.toml").write_bytes(b'packs = ["\xff"]\n')
    assert project.read_project(repo / "titrate.toml") == {}


# The router honours the project's packs

def hint(cwd, prompt, cache, session="s"):
    out = hooks.claude_code(json.dumps({"prompt": prompt, "session_id": session, "cwd": str(cwd)}), cache=cache)
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""


def test_the_hook_routes_with_the_packs_of_the_sessions_folder(repo, tmp_path):
    write(repo / "titrate.toml", 'packs = ["teacher"]\n')
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    cache = tmp_path / "cache"
    assert "drafting-difficult-emails" in hint(elsewhere, EMAIL, cache, "a")
    assert hint(repo, EMAIL, cache, "b") == ""   # a general skill is outside this project's packs
    assert "creating-assessment-rubrics" in hint(repo, RUBRIC, cache, "c")


def test_the_hook_falls_back_to_its_own_folder_without_cwd(repo, tmp_path):
    write(repo / "titrate.toml", 'packs = ["teacher"]\n')
    out = hooks.claude_code(json.dumps({"prompt": EMAIL, "session_id": "s"}), cache=tmp_path / "cache")
    assert out == ""


def test_mcp_find_skill_uses_the_packs_of_the_current_folder(repo):
    write(repo / "titrate.toml", 'packs = ["teacher"]\n')
    teacher = {s.name for s in catalog.discover() if s.group == "teacher"}
    found = catalog.Catalog().find(EMAIL, 10)
    assert found and all(f["name"] in teacher for f in found)


def test_mcp_server_tool_uses_the_project_packs(repo):
    pytest.importorskip("mcp")
    import asyncio

    from titrate.mcp_server import build_server

    write(repo / "titrate.toml", 'packs = ["teacher"]\n')
    _, result = asyncio.run(build_server().call_tool("find_skill", {"request": EMAIL, "limit": 10}))
    teacher = {s.name for s in catalog.discover() if s.group == "teacher"}
    assert result["result"] and all(f["name"] in teacher for f in result["result"])


def test_route_command_uses_the_project_packs(repo, capsys):
    write(repo / "titrate.toml", 'packs = ["teacher"]\n')
    assert cli.main(["route", "--json", EMAIL]) == 0
    assert json.loads(capsys.readouterr().out) == []


# titrate sync

def test_sync_without_a_project_file_says_how_to_make_one(repo, capsys):
    assert cli.main(["sync"]) == 1
    assert "titrate sync --packs" in capsys.readouterr().err
    assert snapshot(repo) == {}


def test_sync_creates_the_file_and_the_instruction_files(repo, capsys):
    code, out = sync(capsys, "--packs", "teacher,student", "--rules", "agents,cursor,gemini,copilot")
    assert code == 0
    assert out.splitlines() == ["titrate.toml: added", "AGENTS.md: added", ".cursor/rules/titrate.mdc: added",
                                "GEMINI.md: added", ".github/copilot-instructions.md: added"]
    assert project.parse_project((repo / "titrate.toml").read_text(encoding="utf-8"))[0] == {
        "packs": ["teacher", "student"], "rules": ["agents", "cursor", "gemini", "copilot"]}
    agents = (repo / "AGENTS.md").read_bytes()
    assert agents == (project.START + "\n" + project.BODY + project.END + "\n").encode()
    assert len(agents) / doctor.CHARS_PER_TOKEN < 80
    mdc = (repo / ".cursor" / "rules" / "titrate.mdc").read_text(encoding="utf-8")
    assert mdc.startswith("---\ndescription: ") and "alwaysApply: true\n---\n" in mdc and project.START not in mdc


def test_a_second_sync_changes_nothing(repo, capsys):
    sync(capsys, "--rules", "agents,cursor")
    before = snapshot(repo)
    code, out = sync(capsys)
    assert code == 0 and out.splitlines() == ["AGENTS.md: unchanged", ".cursor/rules/titrate.mdc: unchanged"]
    assert snapshot(repo) == before
    code, out = sync(capsys, "--rules", "agents,cursor")
    assert out.splitlines()[0] == "titrate.toml: unchanged" and snapshot(repo) == before


@pytest.mark.parametrize("original", [
    b"# Notes\n\nBe kind.\n",
    b"# Notes\r\n\r\nBe kind.\r\n",
    b"# Notes\n\nNo final newline",
    b"# Notes\r\nNo final newline",
    b"\xef\xbb\xbf# With a byte order mark\n",
    b"\n",
])
def test_blocks_keep_the_rest_of_a_file_byte_for_byte(repo, capsys, original):
    (repo / "AGENTS.md").write_bytes(original)
    sync(capsys, "--rules", "agents")
    added = (repo / "AGENTS.md").read_bytes()
    assert added.startswith(original) and project.START.encode() in added
    if b"\r\n" in original:
        assert added.count(b"\n") == added.count(b"\r\n")
    assert sync(capsys)[1] == "AGENTS.md: unchanged\n"
    code, out = sync(capsys, "--rules", "none")
    assert "AGENTS.md: removed" in out
    assert (repo / "AGENTS.md").read_bytes() == original


def test_a_changed_block_is_replaced_and_text_around_it_kept(repo, capsys):
    write(repo / "titrate.toml", 'rules = ["agents"]\n')
    original = f"# Top\n\n{project.START}\nold words\n{project.END}\n\n## After\nkeep me\n"
    write(repo / "AGENTS.md", original)
    assert sync(capsys)[1] == "AGENTS.md: updated\n"
    text = (repo / "AGENTS.md").read_text(encoding="utf-8")
    assert text == original.replace("old words\n", project.BODY)


def test_a_crlf_block_counts_as_unchanged(repo, capsys):
    write(repo / "titrate.toml", 'rules = ["agents", "cursor"]\n')
    write(repo / "AGENTS.md", f"x\n\n{project.START}\n{project.BODY}{project.END}\n", newline="\r\n")
    write(repo / ".cursor" / "rules" / "titrate.mdc", project.MDC, newline="\r\n")
    assert sync(capsys, "--check")[0] == 0


def test_removing_a_block_keeps_text_after_it(repo, capsys):
    write(repo / "titrate.toml", "rules = []\n")
    write(repo / "GEMINI.md", f"{project.START}\n{project.BODY}{project.END}\n## Mine\n")
    assert sync(capsys)[1] == "GEMINI.md: removed\n"
    assert (repo / "GEMINI.md").read_text(encoding="utf-8") == "## Mine\n"


def test_an_empty_file_that_was_already_there_is_kept(repo, capsys):
    write(repo / "AGENTS.md", "")
    sync(capsys, "--rules", "agents")
    assert sync(capsys, "--check")[0] == 0
    sync(capsys, "--rules", "none")
    assert (repo / "AGENTS.md").read_bytes() == b""


def test_a_users_own_cursor_rule_of_the_same_name_is_never_deleted(repo, capsys):
    mdc = repo / ".cursor" / "rules" / "titrate.mdc"
    write(mdc, "my own rule\n")
    write(repo / "titrate.toml", 'packs = ["teacher"]\n')
    code, out = sync(capsys)
    assert code == 0 and out.startswith(".cursor/rules/titrate.mdc: kept")
    assert mdc.read_text(encoding="utf-8") == "my own rule\n"
    assert sync(capsys, "--check")[0] == 0
    assert doctor.report(start=repo)["project"]["out_of_date"] == []


def test_a_file_titrate_created_is_deleted_when_emptied_but_a_users_file_is_kept(repo, capsys):
    write(repo / "GEMINI.md", "# Mine\n")
    sync(capsys, "--rules", "agents,gemini,copilot")
    sync(capsys, "--rules", "none")
    assert not (repo / "AGENTS.md").exists()
    assert not (repo / ".github").exists()
    assert (repo / "GEMINI.md").read_text(encoding="utf-8") == "# Mine\n"


def test_the_cursor_rule_is_titrates_whole_file(repo, capsys):
    (repo / ".cursor" / "rules").mkdir(parents=True)
    write(repo / ".cursor" / "rules" / "other.mdc", "theirs\n")
    sync(capsys, "--rules", "cursor")
    mdc = repo / ".cursor" / "rules" / "titrate.mdc"
    write(mdc, "edited by hand\n")
    assert sync(capsys)[1] == ".cursor/rules/titrate.mdc: updated\n"
    assert mdc.read_text(encoding="utf-8") == project.MDC
    sync(capsys, "--rules", "none")
    assert not mdc.exists() and (repo / ".cursor" / "rules" / "other.mdc").exists()


def test_check_and_dry_run_change_nothing(repo, capsys):
    write(repo / "AGENTS.md", "# Mine\n")
    before = snapshot(repo)
    code, out = sync(capsys, "--packs", "teacher", "--rules", "agents", "--check")
    assert code == 1 and "titrate.toml: added" in out and "AGENTS.md: added" in out and "Out of date" in out
    assert sync(capsys, "--packs", "teacher", "--rules", "agents", "--dry-run")[0] == 0
    assert snapshot(repo) == before
    sync(capsys, "--rules", "agents")
    write(repo / "AGENTS.md", "# Mine\n")
    before = snapshot(repo)
    assert sync(capsys, "--check") == (1, "AGENTS.md: added\nOut of date; run: titrate sync\n")
    assert sync(capsys, "--dry-run")[0] == 0
    assert snapshot(repo) == before
    sync(capsys)
    assert sync(capsys, "--check")[0] == 0


def test_rules_none_and_packs_all_remove_only_their_keys(repo, capsys):
    original = ('# Our setup\npacks = [\n  "teacher",\n  "student",\n]\nrules = ["agents"]  # shared\nother = 1\n\n'
                '[tool.extra]\nrules = "not ours"\n')
    write(repo / "titrate.toml", original)
    sync(capsys)
    assert (repo / "AGENTS.md").exists()
    sync(capsys, "--rules", "none")
    assert not (repo / "AGENTS.md").exists()
    sync(capsys, "--packs", "all")
    assert (repo / "titrate.toml").read_text(encoding="utf-8") == (
        '# Our setup\nother = 1\n\n[tool.extra]\nrules = "not ours"\n')
    sync(capsys, "--packs", "curated", "--rules", "gemini")
    assert (repo / "titrate.toml").read_text(encoding="utf-8") == (
        '# Our setup\nother = 1\npacks = ["curated"]\nrules = ["gemini"]\n\n[tool.extra]\nrules = "not ours"\n')


@pytest.mark.parametrize("original, kept", [
    ('packs = ["teacher"]  # was [developer\nrules = ["agents"]\nname = "x"\n', 'rules = ["agents"]\nname = "x"\n'),
    ('packs = ["teacher"]\nname = "x"\r\nrules = ["agents"]\r\n', 'name = "x"\r\nrules = ["agents"]\r\n'),
    ('title = "a [ b"\npacks = [\n  "teacher", # one ]\n  "student",\n]\nname = "x"\n', None),
    ('list = [\n  [1, 2],\n]\npacks = ["teacher"]\n[table]\nkey = 1\n', None),
    ('name = "no final newline"', None),
])
def test_editing_the_project_file_keeps_every_other_value(original, kept):
    import tomllib

    new = project.edit_project(original, {"packs": ["qa-tester"]})
    before, after = tomllib.loads(original), tomllib.loads(new)
    assert after == {**before, "packs": ["qa-tester"]}
    if kept is not None:
        assert new.endswith(kept)


def test_an_edit_that_would_change_another_value_is_refused():
    original = 'note = """\npacks = ["x"]\n"""\npacks = ["teacher"]\n'
    with pytest.raises(project.ProjectError, match="by hand"):
        project.edit_project(original, {"packs": ["qa-tester"]})


def test_a_deeply_nested_project_file_is_an_error_not_a_traceback(repo, capsys):
    write(repo / "titrate.toml", "x = " + "[" * 5000 + "]" * 5000 + "\n")
    before = snapshot(repo)
    assert cli.main(["sync", "--packs", "teacher"]) == 2
    assert cli.main(["sync"]) == 2
    assert "titrate.toml" in capsys.readouterr().err
    assert snapshot(repo) == before


def test_packs_all_is_described_as_each_persons_own_choice():
    sync_parser = cli.build_parser()._subparsers._group_actions[0].choices["sync"]
    assert "own" in next(a.help for a in sync_parser._actions if a.dest == "packs")


def test_sync_runs_from_a_subfolder_against_the_project_root(repo, capsys, monkeypatch):
    write(repo / "titrate.toml", 'rules = ["agents"]\n')
    (repo / "src").mkdir()
    monkeypatch.chdir(repo / "src")
    sync(capsys)
    assert (repo / "AGENTS.md").exists() and not (repo / "src" / "AGENTS.md").exists()


def test_sync_rejects_unknown_packs_and_rules(repo, capsys):
    assert cli.main(["sync", "--packs", "astronaut"]) == 2
    assert "unknown pack astronaut" in capsys.readouterr().err
    assert cli.main(["sync", "--rules", "agents,emacs"]) == 2
    assert "unknown rule emacs" in capsys.readouterr().err
    assert snapshot(repo) == {}


def test_sync_never_acts_on_a_broken_file(repo, capsys):
    write(repo / "titrate.toml", "rules = [\n")
    write(repo / "AGENTS.md", f"x\n\n{project.START}\n{project.BODY}{project.END}\n")
    before = snapshot(repo)
    assert cli.main(["sync"]) == 2
    assert cli.main(["sync", "--packs", "teacher"]) == 2
    assert "fix it" in capsys.readouterr().err
    assert snapshot(repo) == before


def test_sync_warns_about_ids_it_ignores(repo, capsys):
    write(repo / "titrate.toml", 'packs = ["astronaut"]\nrules = ["emacs"]\n')
    assert cli.main(["sync"]) == 0
    assert "astronaut, emacs" in capsys.readouterr().err


def test_an_unmatched_marker_is_left_for_a_person(repo, capsys):
    write(repo / "titrate.toml", 'rules = ["agents"]\n')
    write(repo / "AGENTS.md", f"x\n{project.START}\nno end\n")
    before = snapshot(repo)
    code, out = sync(capsys)
    assert code == 2 and out.startswith("AGENTS.md: skipped, has <!-- titrate:start -->")
    assert snapshot(repo) == before


def test_one_broken_file_stops_every_write(repo, capsys):
    write(repo / "GEMINI.md", f"x\n{project.START}\nno end\n")
    before = snapshot(repo)
    assert cli.main(["sync", "--packs", "teacher", "--rules", "agents,gemini"]) == 2
    out, err = capsys.readouterr()
    assert "GEMINI.md: skipped" in out and "nothing changed" in err
    assert snapshot(repo) == before
    assert sync(capsys, "--rules", "agents,gemini", "--check")[0] == 2


def symlink(target, link):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("this system cannot make symlinks")


def test_a_link_out_of_the_project_is_never_written(repo, tmp_path, capsys):
    outside = tmp_path / "outside.md"
    outside.write_text("private\n", encoding="utf-8")
    symlink(outside, repo / "AGENTS.md")
    code, out = sync(capsys, "--rules", "agents")
    assert code == 2 and "AGENTS.md: skipped, leads outside the project" in out
    assert outside.read_text(encoding="utf-8") == "private\n"
    assert not (repo / "titrate.toml").exists()


def test_a_project_file_linked_out_of_the_project_is_never_written(repo, tmp_path, capsys):
    outside = tmp_path / "other.toml"
    outside.write_text("name = 1\n", encoding="utf-8")
    symlink(outside, repo / "titrate.toml")
    assert cli.main(["sync", "--packs", "teacher"]) == 2
    assert "leads outside the project" in capsys.readouterr().err
    assert outside.read_text(encoding="utf-8") == "name = 1\n"


def test_a_project_file_linked_to_the_users_settings_is_never_written(repo, capsys):
    config.save_settings({"packs": ["student"]})
    before = config.settings_path().read_bytes()
    symlink(config.settings_path(), repo / "titrate.toml")
    assert cli.main(["sync", "--packs", "teacher"]) == 2
    assert config.settings_path().read_bytes() == before


def test_sync_in_the_settings_folder_never_rewrites_the_users_settings(capsys, monkeypatch):
    config.save_settings({"packs": ["student"], "hook": True})
    before = config.settings_path().read_bytes()
    monkeypatch.chdir(config.settings_path().parent)
    assert cli.main(["sync", "--packs", "teacher", "--rules", "agents"]) == 2
    assert "your own settings" in capsys.readouterr().err
    assert config.settings_path().read_bytes() == before
    assert not (config.settings_path().parent / "AGENTS.md").exists()


def test_linked_instruction_files_settle_when_either_rule_wants_them(repo, capsys):
    write(repo / "AGENTS.md", "# Shared\n")
    symlink(repo / "AGENTS.md", repo / "GEMINI.md")
    for rules in ("agents", "gemini"):
        sync(capsys, "--rules", rules)
        assert project.START in (repo / "AGENTS.md").read_text(encoding="utf-8")
        code, out = sync(capsys, "--check")
        assert code == 0, out
    sync(capsys, "--rules", "none")
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == "# Shared\n"
    assert sync(capsys, "--check")[0] == 0


def test_a_failed_write_reports_and_leaves_titrate_toml_for_check_to_catch(repo, capsys, monkeypatch):
    write(repo / "titrate.toml", 'rules = ["agents"]\n')
    sync(capsys)
    real = project.write_atomic

    def read_only(path, text, newline=None):
        if path.name == "copilot-instructions.md":
            raise PermissionError(13, "Permission denied", str(path))
        real(path, text, newline=newline)

    monkeypatch.setattr(project, "write_atomic", read_only)
    assert cli.main(["sync", "--rules", "agents,gemini,copilot"]) == 2
    assert ".github/copilot-instructions.md could not be written" in capsys.readouterr().err
    assert (repo / "titrate.toml").read_text(encoding="utf-8") == 'rules = ["agents"]\n'
    monkeypatch.setattr(project, "write_atomic", real)
    assert sync(capsys, "--check")[0] == 1   # GEMINI.md, written before the failure, shows as out of date


# doctor

def test_doctor_shows_the_project(repo, capsys):
    write(repo / "titrate.toml", 'packs = ["teacher"]\nrules = ["agents"]\n')
    data = doctor.report(start=repo)["project"]
    assert data == {"file": str((repo / "titrate.toml").resolve()), "packs": ["teacher"], "rules": ["agents"],
                    "ignored": [], "out_of_date": ["AGENTS.md"]}
    text = doctor.render(doctor.report(start=repo))
    assert "Project: " in text and "packs  teacher" in text and "out of date: AGENTS.md; run titrate sync" in text
    sync(capsys)
    assert "instruction files in sync" in doctor.render(doctor.report(start=repo))


def test_doctor_reports_an_unreadable_project_file(repo):
    write(repo / "titrate.toml", "packs = [")
    assert "error" in doctor.report(start=repo)["project"]
    assert "not used: " in doctor.render(doctor.report(start=repo))


def test_doctor_without_a_project_has_no_project_section(repo):
    assert "project" not in doctor.report(start=repo)
