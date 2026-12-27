import asyncio
import json
import os
import sys

import pytest

from titrate.catalog import Catalog


@pytest.fixture(scope="module")
def catalog():
    return Catalog()


def test_find_returns_ranked_candidates_with_summaries(catalog):
    found = catalog.find("I need to write a firm but polite email to my landlord about the broken heating")
    assert found[0]["name"] == "drafting-difficult-emails"
    assert set(found[0]) == {"name", "summary", "score"} and found[0]["summary"]


def test_find_limit_is_clamped(catalog):
    assert len(catalog.find("write a rubric for my essay task", limit=50)) <= 10
    assert len(catalog.find("write a rubric for my essay task", limit=0)) == 1


def test_read_returns_the_skill_instructions(catalog):
    text = catalog.read("drafting-difficult-emails")
    assert text.startswith("---") and "name: drafting-difficult-emails" in text


@pytest.mark.parametrize(
    "file",
    ["../writing-cover-letters/SKILL.md", "../../roles.yml", "/etc/passwd", "C:/Windows/win.ini", "PROMPT.md/../../x.md"],
)
def test_read_never_leaves_the_skill_folder(catalog, file):
    with pytest.raises((PermissionError, LookupError)):
        catalog.read("drafting-difficult-emails", file)


def test_read_unknown_skill_points_to_search(catalog):
    with pytest.raises(LookupError, match="use find_skill"):
        catalog.read("no-such-skill")


def test_read_lists_supporting_files_when_one_is_missing(catalog):
    with pytest.raises(LookupError, match="supporting files"):
        catalog.read("drafting-difficult-emails", "missing.md")


def test_tool_definitions_stay_small():
    pytest.importorskip("mcp")
    from titrate.mcp_server import build_server

    tools = asyncio.run(build_server().list_tools())
    assert sorted(t.name for t in tools) == ["find_skill", "get_skill"]
    size = sum(len(json.dumps(t.model_dump(exclude_none=True))) for t in tools)
    assert size / 4 < 400, f"tool definitions cost about {size // 4} tokens in every session"


def test_server_answers_over_stdio_like_an_ai_tool():
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def talk():
        params = StdioServerParameters(command=sys.executable, args=["-m", "titrate.cli", "mcp"])
        async with stdio_client(params, sys.__stderr__) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = sorted(t.name for t in (await session.list_tools()).tools)
                found = await session.call_tool("find_skill", {"request": "write a rubric for my essay task"})
                text = await session.call_tool("get_skill", {"name": "creating-assessment-rubrics"})
                return names, found, text

    names, found, text = asyncio.run(asyncio.wait_for(talk(), timeout=60))
    assert names == ["find_skill", "get_skill"]
    assert not found.isError and "creating-assessment-rubrics" in found.content[0].text
    assert not text.isError and "name: creating-assessment-rubrics" in text.content[0].text


def test_memory_tools_appear_only_when_memory_is_on(make_cfg, catalog):
    pytest.importorskip("mcp")
    from titrate.mcp_server import build_server, open_memory

    def names() -> list[str]:
        memory = open_memory(hold=False)
        try:
            return sorted(t.name for t in asyncio.run(build_server(catalog, memory).list_tools()))
        finally:
            if memory:
                memory.close()

    assert names() == ["find_skill", "get_skill"]  # no settings file at all
    make_cfg(enabled=False)
    assert names() == ["find_skill", "get_skill"]
    make_cfg()
    assert names() == ["find_skill", "get_skill", "memory_get", "memory_recent", "memory_search", "memory_status",
                       "memory_write"]


def test_unreadable_settings_keep_the_skills_tools_and_say_so_once(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from titrate.config import settings_path

    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text("[memory]\nenabled = maybe\n", encoding="utf-8")

    async def talk(errlog):
        params = StdioServerParameters(command=sys.executable, args=["-m", "titrate.cli", "mcp"], env=dict(os.environ))
        async with stdio_client(params, errlog=errlog) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            return sorted(t.name for t in (await session.list_tools()).tools)

    with open(tmp_path / "stderr.txt", "w+", encoding="utf-8") as errlog:
        names = asyncio.run(asyncio.wait_for(talk(errlog), timeout=60))
        errlog.seek(0)
        said = [line for line in errlog.read().splitlines() if line.startswith("titrate:")]
    assert names == ["find_skill", "get_skill"]
    assert len(said) == 1 and "memory tools left out" in said[0]


def test_oversized_files_are_refused(catalog, monkeypatch):
    import titrate.catalog as module

    monkeypatch.setattr(module, "MAX_BYTES", 10)
    with pytest.raises(PermissionError, match="larger than"):
        catalog.read("drafting-difficult-emails")
