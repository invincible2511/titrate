import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_command_reference_matches_the_code():
    sys.path.insert(0, str(ROOT / "tools"))
    import build_cli_docs

    page = (ROOT / "docs" / "reference" / "cli.md").read_text(encoding="utf-8")
    assert page == build_cli_docs.render(), "run: python tools/build_cli_docs.py"


def test_every_docs_page_is_in_the_navigation():
    nav = (ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    pages = [p.relative_to(ROOT / "docs").as_posix() for p in (ROOT / "docs").rglob("*.md")]
    assert [p for p in pages if p not in nav] == []


def test_the_support_page_lists_every_tool_titrate_install_connects(tmp_path):
    from titrate.install import mcp_targets

    page = (Path(__file__).resolve().parent.parent / "docs" / "reference" / "support.md").read_text(encoding="utf-8")
    tools = {t["tool"] for t in mcp_targets(tmp_path, "titrate")} | {"Claude Code", "Codex"}
    assert all(f"| {tool.replace('(Copilot)', '(GitHub Copilot)')} |" in page for tool in tools)
