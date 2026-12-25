import json

import pytest

from titrate import cli, doctor, router


@pytest.fixture
def home(tmp_path, monkeypatch):
    # A fake home, cache and app settings folder and an empty PATH, so nothing here reads or writes this machine.
    home = tmp_path / "home"
    home.mkdir()
    for var in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "cache"))
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "appconfig"))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(doctor.Path, "home", lambda: home)
    return home


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_detects_tools_by_their_settings_folders(home):
    (home / ".claude").mkdir()
    (doctor.app_config_dir(home) / "Code" / "User").mkdir(parents=True)
    found = {t["tool"]: t for t in doctor.detect_tools(home)}
    assert set(found) == {"Claude Code", "VS Code"}
    assert found["VS Code"] == {"tool": "VS Code", "command": False, "config": True}


def test_no_tools_found_in_an_empty_home(home):
    assert doctor.detect_tools(home) == []


def test_detects_a_hook_and_an_mcp_server_from_parsed_settings(home):
    write(home / ".claude" / "settings.local.json",
          json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{"command": "titrate hook claude-code"}]}]}}))
    write(home / ".copilot" / "mcp-config.json",
          json.dumps({"mcpServers": {"titrate": {"type": "stdio", "command": "titrate", "args": ["mcp"]}}}))
    write(home / ".config" / "opencode" / "opencode.json", json.dumps({"mcp": {"servers": {"titrate": {}}}}))
    connections = doctor.detect_connections(home)
    assert connections["Claude Code hook"] is True
    assert connections["VS Code (Copilot) MCP"] is True
    assert connections["OpenCode MCP"] is True
    assert connections["Cursor MCP"] is False


def test_detects_the_plugin_and_warns_when_install_also_connects_claude_code(home):
    write(home / ".claude" / "settings.json", json.dumps({"enabledPlugins": {"titrate@titrate": True, "other@x": True}}))
    connections = doctor.detect_connections(home)
    assert connections["Claude Code plugin"] is True and not doctor.doubled(connections)
    write(home / ".claude" / "settings.json", json.dumps({
        "enabledPlugins": {"titrate@titrate": True},
        "hooks": {"UserPromptSubmit": [{"hooks": [{"command": "/x/titrate", "args": ["hook", "claude-code"]}]}]}}))
    assert doctor.doubled(doctor.detect_connections(home))
    assert "both connect Claude Code" in doctor.render(doctor.report(home))


def test_a_disabled_plugin_is_not_a_connection(home):
    write(home / ".claude" / "settings.json", json.dumps({"enabledPlugins": {"titrate@titrate": False}}))
    assert doctor.detect_connections(home)["Claude Code plugin"] is False


def test_the_word_titrate_elsewhere_is_not_a_connection(home):
    write(home / ".cursor" / "mcp.json", json.dumps({"mcpServers": {"other": {"args": ["titrate"]}}, "note": "titrate"}))
    assert doctor.detect_connections(home)["Cursor MCP"] is False


def test_settings_that_are_not_plain_json_fall_back_to_text(home):
    write(home / ".gemini" / "settings.json", '// comment\n{"mcpServers": {"titrate": {}}}')
    assert doctor.detect_connections(home)["Gemini CLI MCP"] is True


def test_measuring_mcp_cost_writes_nothing(home):
    pytest.importorskip("mcp")
    cost = doctor.mcp_tokens()
    assert 100 < cost < 600
    assert not router.cache_dir().exists()


def test_listing_cost_grows_with_descriptions():
    class Skill:
        def __init__(self, name, description):
            self.name, self.description = name, description

    small = doctor.listing_tokens([Skill("a", "Short.")])
    large = doctor.listing_tokens([Skill("a", "Short."), Skill("b", "A much longer description " * 10)])
    assert 0 < small < large


def test_report_shows_costs_tools_and_budget(home, monkeypatch):
    monkeypatch.setattr(doctor, "mcp_tokens", lambda memory=False, ladder=False: 300)
    data = doctor.report(home=home, budget=10)
    assert data["skills"] > 0
    assert data["token_costs"]["router hook (standing)"] == 0
    assert data["token_costs"]["list every skill up front"] > 1000
    assert data["tools_found"] == []
    assert data["budget"] == {"tokens": 10, "standing_cost": 300, "over": True, "mcp_measured": True}


def test_report_without_the_mcp_extra_says_so(home, monkeypatch):
    monkeypatch.setattr(doctor, "mcp_tokens", lambda memory=False, ladder=False: None)
    data = doctor.report(home=home, budget=10)
    assert data["mcp_extra_installed"] is False
    assert "MCP tools (standing)" not in data["token_costs"]
    text = doctor.render(data)
    assert "not available" in text and "their cost was not counted" in text


def test_cli_doctor_json_and_budget_exit_code(home, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "mcp_tokens", lambda memory=False, ladder=False: 300)
    assert cli.main(["doctor", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["token_costs"]["MCP tools (standing)"] == 300
    assert cli.main(["doctor", "--budget", "100"]) == 1
    assert "over your budget" in capsys.readouterr().out
    assert cli.main(["doctor", "--budget", "1000"]) == 0


def test_connections_follow_claude_config_dir(home, monkeypatch, tmp_path):
    custom = tmp_path / "claude-config"
    write(custom / "settings.json", json.dumps({"hooks": {"x": [{"hooks": [{"command": "titrate", "args": ["hook", "claude-code"], "type": "command"}]}]}}))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(custom))
    assert doctor.detect_connections(home)["Claude Code hook"] is True    # the exec form install writes
    write(custom / "settings.json", json.dumps({"hooks": {"x": [{"hooks": [{"command": "titrate hook claude-code"}]}]}}))
    assert doctor.detect_connections(home)["Claude Code hook"] is True


def test_doctor_sees_the_hook_install_writes(home):
    from titrate import install

    (home / ".claude").mkdir()
    install.add_claude_hook(home, "/opt/bin/titrate")
    assert doctor.detect_connections(home)["Claude Code hook"] is True


def test_detects_a_codex_mcp_server_from_its_toml(home):
    write(home / ".codex" / "config.toml", 'model = "x"\n\n[mcp_servers.titrate]\ncommand = "titrate"\nargs = ["mcp"]\n')
    assert doctor.detect_connections(home)["Codex MCP"] is True


def test_codex_toml_that_does_not_parse_falls_back_to_text(home):
    write(home / ".codex" / "config.toml", 'model = = broken\n[mcp_servers.titrate]\ncommand = "titrate"\n')
    assert doctor.detect_connections(home)["Codex MCP"] is True


def test_the_word_titrate_elsewhere_in_codex_toml_is_not_a_connection(home):
    path = home / ".codex" / "config.toml"
    write(path, 'model = "titrate"\n[mcp_servers.other]\ncommand = "titrate"\nargs = ["mcp"]\n[titrate]\nx = 1\n')
    assert doctor.detect_connections(home)["Codex MCP"] is False
    write(path, 'model = = "titrate"\n[mcp_servers.other]\ncommand = "titrate"\n')
    assert doctor.detect_connections(home)["Codex MCP"] is False


def test_codex_follows_codex_home(home, monkeypatch, tmp_path):
    custom = tmp_path / "codex-home"
    write(custom / "config.toml", '[mcp_servers.titrate]\ncommand = "titrate"\n')
    monkeypatch.setenv("CODEX_HOME", str(custom))
    assert doctor.detect_connections(home)["Codex MCP"] is True
    assert {"tool": "Codex", "command": False, "config": True} in doctor.detect_tools(home)
