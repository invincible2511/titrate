import json

import pytest

from titrate import config, install, wizard

EXE = "/opt/titrate/bin/titrate"


class ScriptedAsker:
    """Answers questions from a script, and records what was asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def _next(self, kind, message, options=None):
        self.asked.append((kind, message, options))
        return self.answers.pop(0)

    def confirm(self, message, default=True):
        return self._next("confirm", message)

    def select(self, message, choices, default=None):
        return self._next("select", message, [v for _, v in choices])

    def checkbox(self, message, choices):
        self.checked = [v for _, v, on in choices if on]
        return self._next("checkbox", message, [v for _, v, _ in choices])


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(install.Path, "home", lambda: home)
    monkeypatch.setattr(install, "find_executable", lambda: (EXE, ""))
    monkeypatch.setattr(wizard, "mcp_tokens", lambda memory=False, coord=False: 292 + 673 * memory + 543 * coord)
    return home


def test_full_setup_connects_claude_code_with_chosen_packs(home):
    (home / ".claude").mkdir()
    ask = ScriptedAsker("custom", ["teacher", "student"], ["hook", "mcp"], True)
    lines = []
    assert wizard.run(ask, out=lines.append, home=home) == 0
    assert config.chosen_packs() == ["teacher", "student"]
    settings = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"] == EXE
    assert any("Claude Code: connected" in line for line in lines) and not any("UserPromptSubmit" in line for line in lines)
    packs_question = ask.asked[1]
    assert packs_question[2][0] == wizard.ALL and "teacher" in packs_question[2]


def test_all_skills_means_no_pack_filter(home):
    (home / ".claude").mkdir()
    assert wizard.run(ScriptedAsker("custom", [wizard.ALL], ["hook"], True), out=lambda _: None, home=home) == 0
    assert config.chosen_packs() is None


def test_connect_options_only_offer_what_is_possible(home, monkeypatch):
    ask = ScriptedAsker("custom", [wizard.ALL], [], True)                      # no Claude Code
    assert wizard.run(ask, out=lambda _: None, home=home) == 0
    assert ask.asked[2][2] == ["mcp", "memory"]


def test_memory_is_offered_ticked_and_brings_the_mcp_server(home):
    (home / ".cursor").mkdir()
    ask, lines = ScriptedAsker("custom", [wizard.ALL], ["memory"], True), []
    assert wizard.run(ask, out=lines.append, home=home) == 0
    assert ask.checked == ["mcp", "memory"] and any("turn memory on" in line for line in lines)
    assert config.load_settings()["memory"] == {"enabled": True}
    assert (home / ".cursor" / "mcp.json").exists()


def test_unticking_memory_leaves_it_off(home):
    assert wizard.run(ScriptedAsker("custom", [wizard.ALL], ["mcp"], True), out=lambda _: None, home=home) == 0
    assert "memory" not in config.load_settings()


def test_memory_turned_off_before_is_offered_unticked(home):
    config.save_settings({"memory": {"enabled": False}})
    ask = ScriptedAsker("custom", [wizard.ALL], ["mcp"], True)
    assert wizard.run(ask, out=lambda _: None, home=home) == 0
    assert ask.checked == ["mcp"] and config.load_settings()["memory"] == {"enabled": False}


def test_memory_is_left_to_a_second_brain_connected_on_its_own(home):
    (home / ".cursor").mkdir()
    entry = {"mcpServers": {"second-brain": {"command": "/opt/second-brain", "args": ["mcp"]}}}
    (home / ".cursor" / "mcp.json").write_text(json.dumps(entry), encoding="utf-8")
    ask, lines = ScriptedAsker("custom", [wizard.ALL], ["mcp"], True), []
    assert wizard.run(ask, out=lines.append, home=home) == 0
    assert ask.asked[2][2] == ["mcp"] and any("already keeps your notes here (Cursor MCP)" in line for line in lines)
    assert "second-brain" in json.loads((home / ".cursor" / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    config.save_settings({"memory": {"enabled": True}})   # both on
    lines.clear()
    assert wizard.run(ScriptedAsker("custom", [wizard.ALL], ["mcp"], True), out=lines.append, home=home) == 0
    assert any("notes and tools come twice" in line for line in lines) and not any("leaves memory" in line for line in lines)


def test_saying_no_changes_nothing(home):
    (home / ".claude").mkdir()
    lines = []
    assert wizard.run(ScriptedAsker("custom", [wizard.ALL], ["hook"], False), out=lines.append, home=home) == 1
    assert "Nothing changed." in lines
    assert not (home / ".claude" / "settings.json").exists()
    assert not config.settings_path().exists()


def test_missing_command_is_part_of_the_plan_and_failure_keeps_the_skill_choice(home, monkeypatch):
    (home / ".claude").mkdir()
    monkeypatch.setattr(install, "find_executable", lambda: (None, "the titrate command is not on PATH"))
    lines = []
    assert wizard.run(ScriptedAsker("custom", ["teacher"], ["hook"], True), out=lines.append, home=home) == 2
    plan_line = lines.index("Titrate will:") + 1
    assert lines[plan_line].startswith("  - install the titrate command")
    assert any("Run this yourself" in line for line in lines)        # no uv on the empty PATH
    assert not (home / ".claude" / "settings.json").exists()
    assert config.chosen_packs() == ["teacher"]


def test_declining_the_plan_installs_no_command(home, monkeypatch):
    (home / ".claude").mkdir()
    monkeypatch.setattr(install, "find_executable", lambda: (None, "not on PATH"))
    called = []
    monkeypatch.setattr(wizard, "install_command", lambda out: called.append(1))
    assert wizard.run(ScriptedAsker("custom", [wizard.ALL], ["hook"], False), out=lambda _: None, home=home) == 1
    assert called == []


def test_choosing_all_clears_an_earlier_choice_of_packs(home):
    (home / ".claude").mkdir()
    wizard.run(ScriptedAsker("custom", ["teacher"], ["hook"], True), out=lambda _: None, home=home)
    assert config.chosen_packs() == ["teacher"]
    wizard.run(ScriptedAsker("custom", [wizard.ALL], ["hook"], True), out=lambda _: None, home=home)
    assert config.chosen_packs() is None


def test_an_empty_choice_asks_again(home, monkeypatch):
    ask = ScriptedAsker("custom", [], ["student"], [], True)
    lines = []
    assert wizard.run(ask, out=lines.append, home=home) == 0
    assert "Pick at least one, or All skills." in lines
    assert config.chosen_packs() == ["student"]


def test_setup_reports_a_broken_settings_file_cleanly(monkeypatch, capsys):
    from titrate import cli

    def broken():
        raise config.SettingsError("titrate.toml could not be read")

    monkeypatch.setattr(wizard, "interactive", lambda: True)
    monkeypatch.setattr(wizard, "run", broken)
    assert cli.main(["setup"]) == 2
    assert "could not be read" in capsys.readouterr().err


def test_setup_without_a_terminal_points_to_install(monkeypatch, capsys):
    from titrate import cli

    monkeypatch.setattr(wizard, "interactive", lambda: False)
    assert cli.main(["setup"]) == 2
    assert "titrate install --yes" in capsys.readouterr().err


@pytest.mark.parametrize(("answers", "expected"), [(["keep"], "keep"), (["delete", True], "delete"), (["delete", False], None)])
def test_uninstall_choice(answers, expected):
    assert wizard.choose_uninstall(ScriptedAsker(*answers)) == expected


def test_pack_choices_cover_every_group():
    groups = {value for _, value in wizard.pack_choices()}
    assert "curated" in groups and "teacher" in groups


def test_compaction_is_offered_unticked_and_added_when_chosen(home):
    (home / ".claude").mkdir()
    defaults = {}

    class Recording(ScriptedAsker):
        def checkbox(self, message, choices):
            defaults.update({value: on for _, value, on in choices})
            return super().checkbox(message, choices)

    assert wizard.run(Recording("custom", [wizard.ALL], ["hook", "compact"], True), out=lambda _: None, home=home) == 0
    assert defaults["compact"] is False and defaults["hook"] is True
    settings = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert set(settings["hooks"]) == {"UserPromptSubmit", "PreCompact"}


def test_recommended_asks_one_question_and_turns_the_usual_parts_on(home):
    (home / ".claude").mkdir()
    ask, lines = ScriptedAsker("recommended", True), []
    assert wizard.run(ask, out=lines.append, home=home) == 0
    assert [kind for kind, _, _ in ask.asked] == ["select", "confirm"]
    saved = config.load_settings()
    assert all(saved[part]["enabled"] is True for part in ("memory", "coord", "gate"))
    events = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]
    assert {"UserPromptSubmit", "SessionStart", "PreToolUse", "SessionEnd"} <= set(events) and "PreCompact" not in events


def test_the_last_lines_say_what_to_try_and_whether_this_terminal_knows_the_command(home, monkeypatch):
    (home / ".claude").mkdir()

    def end():
        lines = []
        assert wizard.run(ScriptedAsker("recommended", True), out=lines.append, home=home) == 0
        return lines[-4:]

    monkeypatch.setattr(install, "lasting_command", lambda: EXE)
    done, restart, first, last = end()
    assert done.endswith("Done.") and restart == "Restart Claude Code." and "landlord" in first
    assert last == "To see how things stand, type titrate."
    monkeypatch.setattr(install, "lasting_command", lambda: None)
    assert end()[-1] == "To see how things stand, open a new terminal and type titrate."


def test_without_an_ai_tool_setup_says_so_and_does_not_start_over_each_time(home):
    from titrate import home as screen

    lines = []
    assert not screen.is_set_up()
    assert wizard.run(ScriptedAsker("recommended", True), out=lines.append, home=home) == 0
    said = "\n".join(lines)
    assert "no AI tool is connected yet" in said and "Install one" in said and "Restart" not in said and "Done" not in said
    assert screen.is_set_up()
    lines.clear()
    screen.show(lines.append)
    assert "No AI tool to connect yet" in "\n".join(lines)
    (home / ".cursor").mkdir()   # once there is one, titrate offers to connect it
    assert not screen.is_set_up()


@pytest.mark.parametrize("tool, needs", [("VS Code", "needs GitHub Copilot"), ("Claude Code", "Open Claude Code once")])
def test_a_tool_that_cannot_be_connected_yet_is_no_success_and_no_endless_setup(home, monkeypatch, tool, needs):
    from titrate import home as screen

    monkeypatch.setattr(wizard, "detect_tools", lambda _: [{"tool": tool}])
    lines = []
    assert wizard.run(ScriptedAsker("recommended", True), out=lines.append, home=home) == 0
    assert needs in "\n".join(lines) and "Done" not in "\n".join(lines) and screen.is_set_up()


def test_nothing_to_try_when_the_skill_for_it_is_not_offered_or_the_hook_is_missing(home):
    (home / ".claude").mkdir()
    for packs, tried in ((["teacher"], False), ([wizard.ALL], True)):
        lines = []
        assert wizard.run(ScriptedAsker("custom", packs, ["hook"], True), out=lines.append, home=home) == 0
        assert ("landlord" in "\n".join(lines)) is tried
    config.save_manifest({"changes": []})
    (home / ".claude" / "settings.json").write_text('{"theme": "dark" // mine\n}', encoding="utf-8")
    (home / ".cursor").mkdir()
    lines = []
    assert wizard.run(ScriptedAsker("recommended", True), out=lines.append, home=home) == 0
    assert "Restart Cursor." in lines and "landlord" not in "\n".join(lines)


def test_long_lines_break_between_words_and_line_up(monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "30")
    wizard.say("  - Claude Code: hold heavy commands back for a while")
    wizard.say("")
    wizard.say("  ~/a/very/long/path/that/must/stay/whole.json")
    out = capsys.readouterr().out.split("\n")
    assert out == ["  - Claude Code: hold heavy", "    commands back for a while", "", "  ~/a/very/long/path/that/must/stay/whole.json", ""]


def test_recommended_leaves_memory_to_a_second_brain_that_is_there(home, monkeypatch):
    monkeypatch.setattr(install, "second_brain_connections", lambda home: ["Cursor"])
    ask, lines = ScriptedAsker("recommended", True), []
    assert wizard.run(ask, out=lines.append, home=home) == 0
    assert "memory" not in config.load_settings() and "leaves memory to it" in "\n".join(lines)


def test_recommended_keeps_the_packs_chosen_before(home):
    config.save_settings({"packs": ["teacher"]})
    assert wizard.run(ScriptedAsker("recommended", True), out=lambda _: None, home=home) == 0
    assert config.chosen_packs() == ["teacher"]
