"""Library agents go into Claude Code and OpenCode in each tool's format, and never over a file the user owns."""


import pytest

from titrate import agents, cli, config, install
from titrate.skills import split_front_matter

EXE = "/opt/titrate/bin/titrate"
REVIEWER = """---
name: code-reviewer
description: "Reviews a diff for correctness and missing tests in its own context: returns ranked findings."
tools: [read, search, shell]
license: CC-BY-4.0
---

You review code.

## How

1. Read the diff.
"""


@pytest.fixture
def library(tmp_path, monkeypatch):
    root = tmp_path / "library"
    (root / "agents").mkdir(parents=True)
    (root / "agents" / "code-reviewer.md").write_text(REVIEWER, encoding="utf-8")
    (root / "agents" / "README.md").write_text("# Agents\n", encoding="utf-8")
    (root / "agents" / "broken.md").write_text("no front matter\n", encoding="utf-8")
    (root / "evals" / "agents").mkdir(parents=True)
    (root / "evals" / "agents" / "code-reviewer.yml").write_text(
        'agent: code-reviewer\nshould_trigger:\n  - "review my diff"\nshould_not_trigger:\n  - "fix the bug"\n', "utf-8")
    monkeypatch.setattr(agents, "content_root", lambda: root)
    return root


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".config" / "opencode").mkdir(parents=True)
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "appconfig"))
    for var in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "cache"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(install.Path, "home", lambda: home)
    return home


def test_discover_reads_the_library_and_skips_what_it_cannot(library):
    found = agents.discover()
    assert [(a.name, a.tools) for a in found] == [("code-reviewer", ["read", "search", "shell"])]
    assert agents.load_examples() == ({"code-reviewer": ["review my diff"]}, {"code-reviewer": ["fix the bug"]})


def test_each_tool_gets_its_own_format(library):
    reviewer = agents.discover()[0]
    meta, body = split_front_matter(agents.render(reviewer, "Claude Code"))
    assert meta == {"name": "code-reviewer", "description": reviewer.description, "tools": "Read, Grep, Glob, Bash"}
    assert body.strip().startswith("You review code.")
    meta, _ = split_front_matter(agents.render(reviewer, "OpenCode"))
    assert meta == {"description": reviewer.description, "mode": "subagent", "tools": {"edit": False, "write": False, "patch": False, "webfetch": False}}
    reviewer.tools = ["read", "shell", "mcp"]   # MCP tools have no fixed names, so the agent gets every tool
    assert "tools" not in split_front_matter(agents.render(reviewer, "Claude Code"))[0]


def test_install_writes_both_tools_and_uninstall_removes_them(library, home):
    changes = install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    assert {(c["tool"], c["status"]) for c in changes} == {("Claude Code", "added"), ("OpenCode", "added")}
    claude = home / ".claude" / "agents" / "code-reviewer.md"
    opencode = home / ".config" / "opencode" / "agents" / "code-reviewer.md"
    assert claude.is_file() and opencode.is_file()
    assert install.report_lines(changes) == ["Claude Code (1 agent): added", "OpenCode (1 agent): added"]
    again = install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    assert {c["status"] for c in again} == {"already there"}
    install.uninstall(delete_data=False)
    assert not claude.exists() and not opencode.exists()
    assert config.load_manifest()["changes"] == []


def test_a_file_the_user_owns_or_changed_is_never_touched(library, home):
    mine = home / ".claude" / "agents" / "code-reviewer.md"
    mine.parent.mkdir()
    mine.write_text("my own reviewer\n", encoding="utf-8")
    change = install.add_agent("Claude Code", mine.parent, agents.discover()[0])
    assert change["status"] == "skipped" and "already have" in change["reason"]
    assert mine.read_text(encoding="utf-8") == "my own reviewer\n"

    install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    theirs = home / ".config" / "opencode" / "agents" / "code-reviewer.md"
    theirs.write_text(theirs.read_text(encoding="utf-8") + "\nMy note.\n", encoding="utf-8")
    later = install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    assert any(c["tool"] == "OpenCode" and c.get("reason") == install.KEPT for c in later)
    report = install.uninstall(delete_data=False)
    assert theirs.is_file() and "My note." in theirs.read_text(encoding="utf-8")
    assert any(install.KEPT in line for line in report) and config.load_manifest()["changes"] == []


def test_a_newer_library_updates_an_unchanged_file(library, home):
    install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    (library / "agents" / "code-reviewer.md").write_text(REVIEWER.replace("You review code.", "You review."), "utf-8")
    changes = install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    assert {c["status"] for c in changes} == {"updated"}
    install.uninstall(delete_data=False)
    assert not (home / ".claude" / "agents" / "code-reviewer.md").exists()


def test_the_install_command_takes_agents(library, home, capsys):
    assert cli.main(["install", "--exe", EXE, "--yes", "--no-hook", "--no-mcp", "--agents", "nope"]) == 2
    assert "unknown agents: nope" in capsys.readouterr().err
    assert cli.main(["install", "--exe", EXE, "--yes", "--no-hook", "--no-mcp", "--agents"]) == 0
    out = capsys.readouterr().out
    assert "add 1 agent to" in out and "Claude Code (1 agent): added" in out


def test_the_library_agents_pass_their_own_trigger_cases():
    """Each real agent is in the top three for at least two in three of its requests, each hidden from the index in
    turn, and at most one near miss picks it first: the same bar as the skill audit."""
    from titrate.router import build_index, candidates, route

    found = agents.discover()
    if not found:
        pytest.skip("the library checkout has no agents yet")
    should, should_not = agents.load_examples()
    failing = []
    for a in found:
        top3 = 0
        for prompt in should[a.name]:
            index = build_index(found, {n: [e for e in ex if not (n == a.name and e == prompt)] for n, ex in should.items()})
            top3 += a.name in [h.name for h in candidates(index, prompt, 3)]
        index = build_index(found, should)
        fires = sum(1 for p in should_not[a.name] if [h.name for h in route(index, p)][:1] == [a.name])
        if top3 < 2 / 3 * len(should[a.name]) or fires > 1:
            failing.append(f"{a.name}: top-3 {top3}/{len(should[a.name])}, near misses first {fires}")
    assert failing == []


def test_an_agent_name_taken_elsewhere_is_left_alone(library, home):
    claude = home / ".claude" / "agents"
    claude.mkdir()
    (claude / "my-review.md").write_text("---\nname: code-reviewer\ndescription: mine\n---\nMine.\n", "utf-8")
    singular = home / ".config" / "opencode" / "agent"
    singular.mkdir()
    (singular / "code-reviewer.md").write_text("---\ndescription: mine\n---\nMine.\n", "utf-8")
    changes = install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    assert {(c["tool"], c["status"]) for c in changes} == {("Claude Code", "skipped"), ("OpenCode", "skipped")}
    assert not (claude / "code-reviewer.md").exists()
    assert not (home / ".config" / "opencode" / "agents" / "code-reviewer.md").exists()


def test_a_lost_install_record_does_not_orphan_titrates_files(library, home):
    install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    config.manifest_path().unlink()
    changes = install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    assert {c["status"] for c in changes} == {"updated"}
    install.uninstall(delete_data=False)
    assert not (home / ".claude" / "agents" / "code-reviewer.md").exists()


def test_agents_alone_need_no_lasting_command(library, home, monkeypatch, capsys):
    monkeypatch.setattr(install, "find_executable", lambda: (None, "not on PATH"))
    assert cli.main(["install", "--yes", "--no-hook", "--no-mcp", "--agents", "code-reviewer"]) == 0
    assert (home / ".claude" / "agents" / "code-reviewer.md").is_file()
    assert cli.main(["install", "--yes", "--no-hook", "--no-mcp", "--agents", ","]) == 2
    assert "none named" in capsys.readouterr().err


def test_doctor_survives_odd_records_and_counts_agents_in_the_budget(library, home):
    from titrate import doctor

    install.install(home, EXE, hook=False, mcp=False, packs=None, agents=agents.discover())
    manifest = config.load_manifest()
    manifest["changes"] += [{"kind": "agent", "tool": "X", "file": None}, {"kind": "agent", "file": 5},
                            {"kind": "agent", "tool": "Y"}]
    config.save_manifest(manifest)
    data = doctor.report(home, budget=1)
    assert data["agents"]["installed"] == {"Claude Code": 1, "OpenCode": 1}
    assert data["budget"]["standing_cost"] >= agents.listing_tokens(agents.discover())
