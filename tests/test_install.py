import json
import subprocess

import pytest

from titrate import cli, config, install

EXE = "/opt/titrate/bin/titrate"
CODEX = "/fake/bin/codex"


@pytest.fixture
def home(tmp_path, monkeypatch):
    # Fake home, config, cache and app folders and an empty PATH: nothing here touches this machine's tools.
    home = tmp_path / "home"
    home.mkdir()
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "appconfig"))
    for var in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "cache"))
    for var in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(install.Path, "home", lambda: home)
    return home


@pytest.fixture
def codex(home, monkeypatch):
    # A fake `codex` command on PATH that edits config.toml in CODEX_HOME as the real one does; set "fail" to break it.
    fake = {"calls": [], "fail": False}

    def run(cmd, env=None, **kwargs):
        fake["calls"].append(cmd)
        if fake["fail"]:
            return subprocess.CompletedProcess(cmd, 1, "", "could not write config.toml")
        path = install.Path(env["CODEX_HOME"]) / "config.toml"
        if cmd[2] == "add":
            path.write_text(f'[mcp_servers.titrate]\ncommand = {json.dumps(cmd[5])}\nargs = ["mcp"]\n', "utf-8")
        else:
            path.write_text("", "utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(install, "which", lambda name: CODEX if name == "codex" else None)
    monkeypatch.setattr(install.subprocess, "run", run)
    return fake


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def our_hooks(settings):
    return [h for g in settings.get("hooks", {}).get("UserPromptSubmit", []) for h in g["hooks"] if h.get("args") == install.HOOK_ARGS]


def test_install_adds_hook_and_mcp_only_for_installed_tools(home):
    (home / ".claude").mkdir()
    (home / ".cursor").mkdir()
    changes = install.install(home, EXE, hook=True, mcp=True, packs=["teacher"])
    statuses = {(c["tool"], c["kind"]): c["status"] for c in changes}
    assert statuses[("Claude Code", "hook")] == "added"
    assert statuses[("Cursor", "mcp")] == "added"
    assert ("Claude Code", "mcp-cli") not in statuses                 # no claude command on PATH here
    assert not (home / ".gemini").exists()                             # tools that are not installed stay untouched
    hook = our_hooks(read(home / ".claude" / "settings.json"))
    assert hook == [{"type": "command", "command": EXE, "args": ["hook", "claude-code"], "timeout": install.HOOK_TIMEOUT}]
    assert read(home / ".cursor" / "mcp.json") == {"mcpServers": {"titrate": {"command": EXE, "args": ["mcp"]}}}
    assert config.load_settings() == {"packs": ["teacher"], "hook": True, "mcp": True}


def test_existing_settings_are_kept_and_backed_up(home):
    settings = home / ".claude" / "settings.json"
    settings.parent.mkdir()
    original = {"model": "x", "hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "other"}]}]}}
    settings.write_text(json.dumps(original), encoding="utf-8")
    change = install.add_claude_hook(home, EXE)
    data = read(settings)
    assert data["model"] == "x"
    assert data["hooks"]["UserPromptSubmit"][0] == original["hooks"]["UserPromptSubmit"][0]
    assert len(our_hooks(data)) == 1
    assert read(install.Path(change["backup"])) == original


def test_install_twice_adds_nothing_new(home):
    (home / ".claude").mkdir()
    install.install(home, EXE, hook=True, mcp=False, packs=None)
    second = install.install(home, EXE, hook=True, mcp=False, packs=None)
    assert second[0]["status"] == "already there"
    assert len(our_hooks(read(home / ".claude" / "settings.json"))) == 1
    assert len(config.load_manifest()["changes"]) == 1


def test_files_that_are_not_plain_json_are_never_rewritten(home):
    path = home / ".cursor" / "mcp.json"
    path.parent.mkdir()
    path.write_text('// my notes\n{"mcpServers": {}}', encoding="utf-8")
    [change] = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Cursor"]
    assert change["status"] == "skipped" and "not plain JSON" in change["reason"]
    assert json.loads(change["paste"]) == {"mcpServers": {"titrate": {"command": EXE, "args": ["mcp"]}}}
    assert path.read_text(encoding="utf-8").startswith("// my notes")


def test_opencode_jsonc_is_left_alone(home):
    folder = home / ".config" / "opencode"
    folder.mkdir(parents=True)
    (folder / "opencode.jsonc").write_text("{}", encoding="utf-8")
    [change] = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "OpenCode"]
    assert change["status"] == "skipped" and not (folder / "opencode.json").exists()


def test_opencode_gets_its_own_entry_shape(home):
    (home / ".config" / "opencode").mkdir(parents=True)
    install.install(home, EXE, hook=False, mcp=True, packs=None)
    data = read(home / ".config" / "opencode" / "opencode.json")
    assert data == {"mcp": {"servers": {"titrate": {"type": "local", "command": [EXE, "mcp"]}}}}


def test_uninstall_removes_only_titrate_and_keeps_later_edits(home):
    (home / ".claude").mkdir()
    (home / ".cursor").mkdir()
    install.install(home, EXE, hook=True, mcp=True, packs=None)
    cursor = home / ".cursor" / "mcp.json"
    data = read(cursor)
    data["mcpServers"]["mine"] = {"command": "mine"}               # the user edits the file after install
    cursor.write_text(json.dumps(data), encoding="utf-8")
    report = install.uninstall(delete_data=False)
    assert read(cursor) == {"mcpServers": {"mine": {"command": "mine"}}}
    assert read(home / ".claude" / "settings.json") == {}
    assert any("Kept your settings" in line for line in report)
    assert config.settings_path().exists() and not config.manifest_path().exists()


def test_uninstall_can_delete_everything(home):
    (home / ".claude").mkdir()
    install.install(home, EXE, hook=True, mcp=False, packs=None)
    install.uninstall(delete_data=True)
    assert not config.config_dir().exists()


def test_cli_install_needs_a_lasting_command(home, capsys):
    (home / ".claude").mkdir()
    assert cli.main(["install", "--yes"]) == 2
    assert "uv tool install titrate-ai" in capsys.readouterr().err


def test_cli_install_can_save_packs_alone_without_a_lasting_command(home, capsys):
    # Running through uvx, as the Claude Code plugin does, only the pack choice needs saving.
    (home / ".claude").mkdir()
    assert cli.main(["install", "--exe", EXE, "--yes"]) == 0
    assert cli.main(["install", "--no-hook", "--no-mcp", "--packs", "teacher", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "No supported AI tools" not in out.split("Titrate will:")[-1] and "save your choices" in out
    assert config.chosen_packs() == ["teacher"]
    saved = config.load_settings()
    assert saved["hook"] is True and saved["mcp"] is True


def test_cli_install_dry_run_changes_nothing(home, capsys):
    (home / ".claude").mkdir()
    assert cli.main(["install", "--exe", EXE, "--dry-run"]) == 0
    assert "name the skill that fits a request" in capsys.readouterr().out
    assert not (home / ".claude" / "settings.json").exists()


def test_cli_install_and_uninstall_round_trip(home, capsys):
    (home / ".claude").mkdir()
    assert cli.main(["install", "--exe", EXE, "--yes", "--packs", "teacher, student"]) == 0
    assert config.chosen_packs() == ["teacher", "student"]
    assert cli.main(["uninstall", "--keep-data"]) == 0
    assert our_hooks(read(home / ".claude" / "settings.json")) == []
    assert config.chosen_packs() == ["teacher", "student"]


def test_cli_uninstall_without_a_terminal_must_say_what_to_keep(home, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert cli.main(["uninstall"]) == 2
    assert "--keep-data or --delete-data" in capsys.readouterr().err


def test_router_index_follows_the_chosen_packs(home):
    from titrate import router

    full = router.load_index(packs=None)
    teacher = router.load_index(packs=["teacher"])
    assert {d["name"] for d in teacher["docs"]} < {d["name"] for d in full["docs"]}
    assert all(d["name"] in {s.name for s in router.discover() if s.group == "teacher"} for d in teacher["docs"])


def test_removing_our_hook_keeps_another_tools_hook_in_the_same_group(home):
    settings = home / ".claude" / "settings.json"
    settings.parent.mkdir()
    other = {"type": "command", "command": "other-tool"}
    ours = {"type": "command", "command": EXE, "args": install.HOOK_ARGS}
    settings.write_text(json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [other, ours]}]}}), encoding="utf-8")
    assert install.remove_claude_hook(settings) == "removed"
    assert read(settings) == {"hooks": {"UserPromptSubmit": [{"hooks": [other]}]}}


def test_a_failed_removal_stays_recorded_for_the_next_uninstall(home):
    (home / ".cursor").mkdir()
    install.install(home, EXE, hook=False, mcp=True, packs=None)
    cursor = home / ".cursor" / "mcp.json"
    cursor.write_text("// now has a comment" + chr(10) + cursor.read_text(encoding="utf-8"), encoding="utf-8")
    report = install.uninstall(delete_data=True)
    assert any("run uninstall again" in line for line in report)
    assert [c["tool"] for c in config.load_manifest()["changes"]] == ["Cursor"]
    assert config.settings_path().exists()                       # nothing deleted while entries remain


def test_unexpected_shapes_are_skipped_and_other_tools_still_connect(home):
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), "utf-8")

    write(home / ".claude" / "settings.json", {"hooks": ["not", "a", "dict"]})
    write(home / ".cursor" / "mcp.json", {"mcpServers": ["not a dict"]})
    (home / ".gemini").mkdir()
    changes = {c["tool"]: c for c in install.install(home, EXE, hook=True, mcp=True, packs=None)}
    assert changes["Claude Code"]["status"] == "skipped"
    assert changes["Cursor"]["status"] == "skipped" and "paste" in changes["Cursor"]
    assert changes["Gemini CLI"]["status"] == "added"
    assert [c["tool"] for c in config.load_manifest()["changes"]] == ["Gemini CLI"]


def test_backups_of_files_with_the_same_name_do_not_overwrite_each_other(home):
    for folder in (".claude", ".gemini"):
        (home / folder).mkdir()
        (home / folder / "settings.json").write_text(json.dumps({"from": folder}), encoding="utf-8")
    changes = install.install(home, EXE, hook=True, mcp=True, packs=None)
    backups = [c["backup"] for c in changes if c.get("backup")]
    assert len(backups) == len(set(backups)) == 2
    assert sorted(read(install.Path(b))["from"] for b in backups) == [".claude", ".gemini"]


def test_a_users_own_titrate_entry_is_left_alone(home):
    path = home / ".cursor" / "mcp.json"
    path.parent.mkdir()
    mine = {"mcpServers": {"titrate": {"command": "my-own-titrate"}}}
    path.write_text(json.dumps(mine), encoding="utf-8")
    [change] = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Cursor"]
    assert change["status"] == "skipped" and read(path) == mine
    assert install.remove_json_mcp(path, ["mcpServers"], {"command": EXE, "args": ["mcp"]}) == "nothing to remove"
    assert read(path) == mine


def test_settings_with_any_characters_round_trip(home):
    pack = "caf" + chr(0xE9) + ' "x" ' + chr(92) + chr(0x1F600)
    config.save_settings({"packs": [pack], "hook": True})
    assert config.load_settings() == {"packs": [pack], "hook": True}


def test_a_broken_settings_file_is_never_overwritten(home, capsys):
    (home / ".claude").mkdir()
    config.settings_path().parent.mkdir(parents=True)
    config.settings_path().write_text("packs = [unclosed", encoding="utf-8")
    with pytest.raises(config.SettingsError):
        install.install(home, EXE, hook=True, mcp=False, packs=None)
    assert config.settings_path().read_text(encoding="utf-8") == "packs = [unclosed"
    assert not (home / ".claude" / "settings.json").exists()
    assert cli.main(["install", "--exe", EXE, "--yes"]) == 2
    assert "could not be read" in capsys.readouterr().err


def test_cli_rejects_unknown_packs(home, capsys):
    assert cli.main(["install", "--exe", EXE, "--yes", "--packs", "teacher,astronaut"]) == 2
    assert "unknown pack astronaut" in capsys.readouterr().err


def test_cli_saves_packs_even_with_no_tools_found(home):
    assert cli.main(["install", "--exe", EXE, "--packs", "teacher"]) == 0
    assert config.chosen_packs() == ["teacher"]


def test_writes_go_through_a_symlinked_settings_file(home, tmp_path):
    real = tmp_path / "dotfiles" / "settings.json"
    real.parent.mkdir()
    real.write_text("{}", encoding="utf-8")
    link = home / ".claude" / "settings.json"
    link.parent.mkdir()
    try:
        link.symlink_to(real)
    except OSError:
        pytest.skip("symlinks not available here")
    install.add_claude_hook(home, EXE)
    assert link.is_symlink() and len(our_hooks(read(real))) == 1


def test_settings_that_cannot_be_saved_stop_install_before_any_change(home, capsys):
    (home / ".claude").mkdir()
    config.settings_path().parent.mkdir(parents=True)
    config.settings_path().write_text("[[extra]]\nnested = 1\n", encoding="utf-8")   # an array of tables
    assert cli.main(["install", "--exe", EXE, "--yes"]) == 2
    assert not (home / ".claude" / "settings.json").exists()
    assert config.load_manifest()["changes"] == []


def test_an_entry_from_an_older_titrate_path_is_repaired(home):
    path = home / ".cursor" / "mcp.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"mcpServers": {"titrate": {"command": "/old/bin/titrate", "args": ["mcp"]}}}), "utf-8")
    [change] = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Cursor"]
    assert change["status"] == "added"
    assert read(path) == {"mcpServers": {"titrate": {"command": EXE, "args": ["mcp"]}}}


def test_a_claude_mcp_entry_never_blocks_uninstall(home):
    config.save_manifest({"changes": [{"tool": "Claude Code", "kind": "mcp-cli"}]})
    report = install.uninstall(delete_data=True)           # no claude command on PATH in these tests
    assert "Claude Code (mcp-cli): nothing to remove" in report
    assert not config.config_dir().exists()


def test_skipped_deletion_is_reported_plainly(home):
    path = home / ".cursor" / "mcp.json"
    (home / ".cursor").mkdir()
    install.install(home, EXE, hook=False, mcp=True, packs=None)
    path.write_text("not json", encoding="utf-8")
    report = install.uninstall(delete_data=True)
    assert any(line.startswith("Did not delete your settings yet") for line in report)


def test_paste_snippet_has_the_full_nesting(home):
    folder = home / ".config" / "opencode"
    folder.mkdir(parents=True)
    (folder / "opencode.jsonc").write_text("{}", encoding="utf-8")
    [change] = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "OpenCode"]
    assert json.loads(change["paste"]) == {"mcp": {"servers": {"titrate": {"type": "local", "command": [EXE, "mcp"]}}}}


def test_cli_packs_all_clears_the_saved_choice(home):
    assert cli.main(["install", "--exe", EXE, "--packs", "teacher"]) == 0
    assert cli.main(["install", "--exe", EXE, "--packs", "all"]) == 0
    assert config.chosen_packs() is None


def test_codex_is_connected_through_its_own_cli_only_when_installed(home, codex):
    assert not [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Codex"]
    (home / ".codex").mkdir()
    assert any(step.startswith("Codex: add the titrate MCP server") for step in install.plan(home, hook=False, mcp=True))
    [change] = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Codex"]
    assert change["status"] == "added" and change["kind"] == "mcp-cli"
    assert codex["calls"] == [[CODEX, "mcp", "add", "titrate", "--", EXE, "mcp"]]
    second = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Codex"]
    assert second[0]["status"] == "already there" and len(codex["calls"]) == 1


def test_codex_is_skipped_without_its_command(home):
    (home / ".codex").mkdir()
    assert not [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Codex"]
    assert not (home / ".codex" / "config.toml").exists()


def test_uninstall_removes_the_codex_entry(home, codex):
    (home / ".codex").mkdir()
    install.install(home, EXE, hook=False, mcp=True, packs=None)
    report = install.uninstall(delete_data=True)
    assert codex["calls"][-1] == [CODEX, "mcp", "remove", "titrate"]
    assert "Codex (mcp-cli): removed" in report
    assert not config.config_dir().exists()


def test_a_failed_codex_removal_stays_recorded_for_the_next_uninstall(home, codex):
    (home / ".codex").mkdir()
    install.install(home, EXE, hook=False, mcp=True, packs=None)
    codex["fail"] = True
    report = install.uninstall(delete_data=True)
    assert "Codex (mcp-cli): could not write config.toml" in report
    assert [c["tool"] for c in config.load_manifest()["changes"]] == ["Codex"]
    codex["fail"] = False
    assert "Codex (mcp-cli): removed" in install.uninstall(delete_data=True)


def test_uninstall_without_the_codex_command_keeps_the_record_until_it_can_remove_the_entry(home, codex, monkeypatch):
    (home / ".codex").mkdir()
    install.install(home, EXE, hook=False, mcp=True, packs=None)
    which = install.which
    monkeypatch.setattr(install, "which", lambda name: None if name == "codex" else which(name))
    install.uninstall(delete_data=True)
    assert [c["tool"] for c in config.load_manifest()["changes"]] == ["Codex"]
    monkeypatch.setattr(install, "which", which)
    assert "Codex (mcp-cli): removed" in install.uninstall(delete_data=True)


def test_a_users_own_codex_entry_is_left_alone(home, codex):
    path = home / ".codex" / "config.toml"
    path.parent.mkdir()
    mine = '[mcp_servers.titrate]\ncommand = "my-own-titrate"\n'
    path.write_text(mine, encoding="utf-8")
    [change] = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Codex"]
    assert change["status"] == "skipped" and "different entry" in change["reason"]
    assert install.codex_mcp("remove", path)["status"] == "nothing to remove"
    assert codex["calls"] == [] and path.read_text(encoding="utf-8") == mine


def test_codex_follows_codex_home(home, codex, tmp_path, monkeypatch):
    custom = tmp_path / "codex-home"
    custom.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(custom))
    [change] = [c for c in install.install(home, EXE, hook=False, mcp=True, packs=None) if c["tool"] == "Codex"]
    assert change["status"] == "added" and change["file"] == str(custom / "config.toml")
    assert "[mcp_servers.titrate]" in (custom / "config.toml").read_text(encoding="utf-8")
    assert not (home / ".codex").exists()


# Hooks on other Claude Code events


def test_hooks_on_several_events_live_side_by_side_and_leave_one_at_a_time(home):
    (home / ".claude").mkdir()
    settings = home / ".claude" / "settings.json"
    user = {"matcher": "manual", "hooks": [{"type": "command", "command": "my-notes"}]}
    settings.write_text(json.dumps({"hooks": {"PreCompact": [user]}}), encoding="utf-8")
    for event in install.CLAUDE_HOOKS:
        change = install.add_claude_hook(home, EXE, event)
        assert change["status"] == "added" and change.get("event", install.PROMPT) == event
        assert install.add_claude_hook(home, EXE, event)["status"] == "already there"
    hooks = read(settings)["hooks"]
    assert hooks["PreCompact"] == [user, {"hooks": [
        {"type": "command", "command": EXE, "args": ["hook", "claude-code", "precompact"], "timeout": install.HOOK_TIMEOUT}]}]
    assert len(our_hooks(read(settings))) == 1
    assert install.remove_claude_hook(settings, "PreCompact") == "removed"
    assert install.remove_claude_hook(settings, "PreCompact") == "nothing to remove"
    hooks = read(settings)["hooks"]
    assert hooks["PreCompact"] == [user] and len(our_hooks(read(settings))) == 1


def test_uninstall_removes_each_recorded_event_and_older_records(home):
    (home / ".claude").mkdir()
    settings = home / ".claude" / "settings.json"
    for event in (install.PROMPT, "PreCompact"):
        install._record(install.add_claude_hook(home, EXE, event))
    changes = config.load_manifest()["changes"]
    assert [c.get("event") for c in changes] == [None, "PreCompact"]   # the router's record is as older releases wrote it
    install.uninstall(delete_data=False)
    assert read(settings) == {}


def test_a_hook_event_this_version_does_not_know_stays_recorded(home):
    (home / ".claude").mkdir()
    settings = home / ".claude" / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    future = {"tool": "Claude Code", "kind": "hook", "file": str(settings), "event": "Stop"}
    config.save_manifest({"changes": [future]})
    report = install.uninstall(delete_data=False)
    assert any("cannot remove a Stop hook" in line for line in report)
    assert config.load_manifest()["changes"] == [future]


def test_install_adds_the_compaction_hook_only_when_asked(home):
    (home / ".claude").mkdir()
    assert not any("compacted" in step for step in install.plan(home, hook=True, mcp=False))
    assert any("compacted" in step for step in install.plan(home, hook=True, mcp=False, features=("compact",)))
    install.install(home, EXE, hook=False, mcp=False, packs=None, features=("compact",))
    hooks = read(home / ".claude" / "settings.json")["hooks"]
    assert list(hooks) == ["PreCompact"]
    assert hooks["PreCompact"][0]["hooks"][0]["args"] == ["hook", "claude-code", "precompact"]
    assert config.load_settings() == {"hook": False, "mcp": False}
    assert [c.get("event") for c in config.load_manifest()["changes"]] == ["PreCompact"]


def test_install_command_takes_compact_and_a_later_install_keeps_it(home, capsys):
    (home / ".claude").mkdir()
    assert cli.main(["install", "--exe", EXE, "--yes", "--no-mcp", "--compact"]) == 0
    out = capsys.readouterr().out
    assert "a session is compacted" in out and "Claude Code: connected\n" in out
    assert cli.main(["install", "--exe", EXE, "--yes", "--no-mcp"]) == 0
    assert set(read(home / ".claude" / "settings.json")["hooks"]) == {"UserPromptSubmit", "PreCompact"}


def test_hooks_follow_the_command_when_it_moves(home):
    (home / ".claude").mkdir()
    install.install(home, "/old/titrate", hook=True, mcp=False, packs=None, features=("coord",))
    path = home / ".claude" / "settings.json"
    other = {"type": "command", "command": "/x/titrate-second-brain", "args": install.HOOK_ARGS}   # connects itself
    data = read(path)
    data["hooks"]["UserPromptSubmit"].append({"hooks": [other]})
    path.write_text(json.dumps(data), encoding="utf-8")
    install.install(home, EXE, hook=True, mcp=False, packs=None)   # hooks not named again follow too
    commands = [h["command"] for groups in read(path)["hooks"].values() for g in groups for h in g["hooks"]]
    assert "/old/titrate" not in commands and commands.count(EXE) == 5 and other["command"] in commands
    again = install.install(home, EXE, hook=True, mcp=False, packs=None, features=("coord",))
    assert {c["status"] for c in again} == {"already there"}


@pytest.mark.parametrize("command, status, ran", [(EXE, "already there", []), ("/old/titrate", "added", ["remove", "add"]),
                                                  ("/mine/server", "added", ["add"])])
def test_claude_codes_entry_follows_the_command_too(home, monkeypatch, command, status, ran):
    (home / ".claude.json").write_text(json.dumps({"mcpServers": {"titrate": {"command": command, "args": ["mcp"]}}}), encoding="utf-8")
    calls = []
    monkeypatch.setattr(install, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(install.subprocess, "run", lambda cmd, **kw: calls.append(cmd[2]) or subprocess.CompletedProcess(cmd, 0, "", ""))
    assert install.claude_mcp("add", EXE)["status"] == status
    assert calls == ran   # for an entry that is not Titrate's, the claude command itself says no


def test_a_claude_code_entry_is_never_lost_or_stripped_when_the_command_moves(home, monkeypatch):
    def saved(**more):
        entry = {"type": "stdio", "command": "/old/titrate", "args": ["mcp"], "env": {}, **more}
        (home / ".claude.json").write_text(json.dumps({"mcpServers": {"titrate": entry}}), encoding="utf-8")

    def claude(cmd, **kw):
        calls.append(cmd[2:3] + cmd[-2:-1])
        return subprocess.CompletedProcess(cmd, int(EXE in cmd), "", "no room")

    calls = []
    monkeypatch.setattr(install, "which", lambda name: "/bin/claude")
    monkeypatch.setattr(install.subprocess, "run", claude)
    saved()
    assert install.claude_mcp("add", EXE)["reason"] == "no room"
    assert calls == [["remove", "--scope"], ["add", EXE], ["add", "/old/titrate"]]
    calls.clear()
    saved(env={"TITRATE_X": "1"})
    assert "settings of your own" in install.claude_mcp("add", EXE)["reason"] and calls == []


def test_a_command_with_another_name_is_connected_once_and_removed_again(home):
    (home / ".claude").mkdir()
    for _ in range(2):
        assert cli.main(["install", "--exe", "/x/titrate-dev", "--yes", "--no-mcp", "--compact"]) == 0
    hooks = read(home / ".claude" / "settings.json")["hooks"]
    assert [len(g["hooks"]) for groups in hooks.values() for g in groups] == [1, 1]
    assert cli.main(["uninstall", "--keep-data"]) == 0
    assert not read(home / ".claude" / "settings.json").get("hooks")


def test_saving_only_the_packs_leaves_the_hooks_alone(home):
    (home / ".claude").mkdir()
    install.install(home, EXE, hook=True, mcp=False, packs=None)
    before = (home / ".claude" / "settings.json").read_bytes()
    install.install(home, "titrate", hook=False, mcp=False, packs=["teacher"])
    assert (home / ".claude" / "settings.json").read_bytes() == before


def test_memory_settings_that_cannot_load_stop_the_install_before_it_changes_anything(home, capsys):
    (home / ".claude").mkdir()
    config.settings_path().parent.mkdir(parents=True, exist_ok=True)
    config.settings_path().write_text("[memory]\ndata_dir = 5\n", encoding="utf-8")
    assert cli.main(["install", "--exe", EXE, "--yes", "--memory"]) == 2
    assert "memory cannot start with your settings" in capsys.readouterr().err
    assert not (home / ".claude" / "settings.json").exists() and "enabled" not in config.settings_path().read_text(encoding="utf-8")


def test_a_lasting_command_is_found_behind_a_temporary_one(tmp_path, monkeypatch):
    name = "titrate.exe" if install.os.name == "nt" else "titrate"
    folders = [tmp_path / "uv" / "cache" / "archive-v0" / "x", tmp_path / "npm" / "_npx" / "y", tmp_path / "bin"]
    for folder in folders:
        folder.mkdir(parents=True)
        (folder / name).write_text("x", encoding="utf-8")
        (folder / name).chmod(0o755)
    monkeypatch.setenv("PATH", install.os.pathsep.join(map(str, folders)))
    assert install.Path(install.find_executable()[0]) == folders[2] / install.Path(install.find_executable()[0]).name
    monkeypatch.setenv("PATH", install.os.pathsep.join(map(str, folders[:2])))
    assert install.find_executable()[0] is None and "temporary" in install.find_executable()[1]


def test_doctor_and_memory_on_say_when_notes_come_twice(home, capsys):
    from titrate import doctor

    (home / ".cursor").mkdir()
    (home / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {"second-brain": {"command": "/b/second-brain", "args": ["mcp"]}}}), encoding="utf-8")
    assert "twice" not in doctor.render(doctor.report(home=home))
    assert cli.main(["memory", "on"]) == 0
    assert "on its own too (Cursor MCP)" in capsys.readouterr().out
    assert "on its own too (Cursor MCP)" in doctor.render(doctor.report(home=home))
