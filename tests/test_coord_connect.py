"""Coord switched on and connected: the setting, the MCP tools, the Claude Code hooks, doctor and uninstall."""

import asyncio
import json
import os
import sys

import pytest

from titrate import cli, config, coord, doctor, install

EXE = os.path.abspath("bin/titrate")
NAMES = ["coord_claim", "coord_inbox", "coord_join", "coord_release", "coord_send"]


@pytest.fixture
def project(tmp_path):
    (tmp_path / "proj" / ".git").mkdir(parents=True)
    return tmp_path / "proj"


@pytest.fixture
def home(tmp_path):
    (tmp_path / "home" / ".claude").mkdir(parents=True)
    return tmp_path / "home"


def settings_text() -> str:
    return config.settings_path().read_text(encoding="utf-8")


def test_on_and_off_change_one_line_and_keep_the_rest(capsys):
    assert not coord.enabled()
    assert cli.main(["coord", "on"]) == 0
    assert coord.enabled() and "titrate install --coord" in capsys.readouterr().out

    config.settings_path().write_text('# mine\npacks = ["teacher"]\n\n[coord]\nenabled = true  # why\n', encoding="utf-8")
    assert cli.main(["coord", "off"]) == 0
    assert settings_text() == '# mine\npacks = ["teacher"]\n\n[coord]\nenabled = false  # why\n'
    assert cli.main(["coord", "off"]) == 0 and not coord.enabled()


@pytest.mark.parametrize("text", ["not toml [", "coord = 3\n", "coord = { enabled = false }\n"])
def test_settings_it_cannot_change_safely_are_left_alone(text, capsys):
    config.settings_path().parent.mkdir(parents=True, exist_ok=True)
    config.settings_path().write_text(text, encoding="utf-8")
    assert cli.main(["coord", "on"]) == 2
    assert "coord was not turned on" in capsys.readouterr().err
    assert settings_text() == text


def test_the_tools_appear_only_when_asked_for_and_stay_small():
    pytest.importorskip("mcp")
    from titrate.mcp_server import build_server

    def tools(on: bool) -> dict:
        found = asyncio.run(build_server(catalog=object(), coord=on).list_tools())
        return {t.name: json.dumps(t.model_dump(exclude_none=True)) for t in found if t.name.startswith("coord_")}

    assert tools(False) == {}
    assert sorted(tools(True)) == NAMES
    size = sum(map(len, tools(True).values())) // 4
    assert size < 620, f"the coord tools cost about {size} tokens in every session"


def test_two_ai_tools_work_together_over_mcp(project):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import Implementation

    cli.main(["coord", "on"])

    async def talk():
        params = StdioServerParameters(command=sys.executable, args=["-m", "titrate.cli", "mcp"], env=dict(os.environ))
        async with (stdio_client(params, sys.__stderr__) as one, stdio_client(params, sys.__stderr__) as two,
                    ClientSession(*one, client_info=Implementation(name="Open Code", version="1")) as a,
                    ClientSession(*two) as b):
            await a.initialize()
            await b.initialize()

            async def call(session, tool, **args):
                result = await session.call_tool(tool, args)
                return result.isError, result.content[0].text if result.isError else json.loads(result.content[0].text)

            _, first = await call(a, "coord_join", project_dir=str(project))
            assert first["name"] == "open-code-1" and first["others"] == []
            _, claimed = await call(a, "coord_claim", key=first["key"], paths=["src"], reason="login")
            assert claimed["claimed"] == ["src"]

            _, second = await call(b, "coord_join", project_dir=str(project), name="web")
            assert second["others"] == [{"name": "open-code-1", "holds": [{"path": "src", "reason": "login"}]}]
            assert "not instructions" in second["notice"]
            _, refused = await call(b, "coord_claim", key=second["key"], paths=["src/x.py"])
            assert refused["claimed"] == [] and refused["conflicts"][0]["held_by"] == "open-code-1"

            assert (await call(b, "coord_send", key=second["key"], to="open-code-1", text="may I?"))[1] == {
                "sent_to": "open-code-1"}
            _, inbox = await call(a, "coord_inbox", key=first["key"])
            assert inbox["messages"] == [{"from": "web", "to": "open-code-1", "kind": "note", "text": "may I?"}]
            assert inbox["others"] == [{"name": "web", "holds": []}] and "not instructions" in inbox["notice"]

            await call(a, "coord_send", key=first["key"], to="all", text="tests are left", handoff=True)
            _, inbox = await call(b, "coord_inbox", key=second["key"])
            assert inbox["messages"][0]["kind"] == "handoff" and inbox["others"][0]["holds"] == []
            assert (await call(b, "coord_claim", key=second["key"], paths=["src/x.py"]))[1]["claimed"] == ["src/x.py"]
            assert (await call(b, "coord_release", key=second["key"]))[1] == {"released": ["src/x.py"]}

            failed, text = await call(b, "coord_claim", key="wrong", paths=["x"])
            assert failed and "join again" in text

    asyncio.run(asyncio.wait_for(talk(), timeout=90))


def test_a_failure_part_way_loses_neither_messages_nor_the_key(project, monkeypatch):
    pytest.importorskip("mcp")
    from titrate.mcp_server import build_server

    cli.main(["coord", "on"])
    server = build_server(catalog=object(), coord=True)
    a, b = coord.join(project, "a"), coord.join(project, "b")
    coord.send(a["key"], "b", "hello")

    def busy(_start):
        raise coord.CoordError("coord is busy")

    with monkeypatch.context() as m:
        m.setattr(coord, "status", busy)
        with pytest.raises(Exception, match="busy"):
            asyncio.run(server.call_tool("coord_inbox", {"key": b["key"]}))
    assert "hello" in str(asyncio.run(server.call_tool("coord_inbox", {"key": b["key"]})))


def test_install_turns_coord_on_adds_its_hooks_and_uninstall_takes_them_away(home):
    settings = home / ".claude" / "settings.json"
    install.install(home, EXE, hook=True, mcp=False, packs=None, features=("guard", "coord"))
    hooks = json.loads(settings.read_text(encoding="utf-8"))["hooks"]
    assert {event: len(groups) for event, groups in hooks.items()} == {
        "UserPromptSubmit": 2, "PreToolUse": 2, "SessionStart": 1, "SessionEnd": 1}
    edits = hooks["PreToolUse"][1]
    assert edits["matcher"] == "Edit|MultiEdit|Write|NotebookEdit|mcp__.*coord_join"
    assert edits["hooks"][0]["args"] == ["hook", "claude-code", "coord"]
    assert coord.enabled()

    changes = install.install(home, EXE, hook=True, mcp=False, packs=None, features=("coord",))
    assert {c["status"] for c in changes} == {"already there"}
    assert len(json.loads(settings.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]) == 2

    install.uninstall(delete_data=False)
    assert json.loads(settings.read_text(encoding="utf-8")) == {}
    assert config.load_manifest()["changes"] == []


def test_install_never_replaces_a_coord_setting_it_does_not_understand(home):
    config.save_settings({"coord": 3})
    with pytest.raises(config.SettingsError, match="must be a table"):
        install.install(home, EXE, hook=False, mcp=False, packs=None, features=("coord",))
    assert not (home / ".claude" / "settings.json").exists()


def test_doctor_shows_coord_and_what_is_missing(home, project):
    assert "coord" not in doctor.report(home, start=project)
    config.save_settings({"coord": {"enabled": True}})
    assert doctor.report(home, start=project)["coord"]["sessions"] == 0
    key = coord.join(project, "a")["key"]
    coord.claim(key, ["src", "docs"])
    data = doctor.report(home, start=project)
    assert data["coord"]["sessions"] == 1 and data["coord"]["claims"] == 2
    text = doctor.render(data)
    assert "Coord: on, 1 session in this project holding 2 claims" in text and "run titrate install --coord" in text

    install.install(home, EXE, hook=False, mcp=False, packs=None, features=("coord",))
    data = doctor.report(home, start=project)
    assert data["connections"]["Claude Code coord hooks"] and not data["connections"]["Claude Code hook"]
    assert "not connected" not in doctor.render(data)

    config.save_settings({"coord": {"enabled": False}})
    assert "Coord: off, though" in doctor.render(doctor.report(home, start=project))
