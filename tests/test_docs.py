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


def test_pages_give_the_real_number_of_skills():
    import re

    from titrate.skills import discover

    count = len(discover())
    for page in (ROOT / "README.md", ROOT / "docs" / "index.md", ROOT / "docs" / "concepts" / "tokens.md"):
        said = {int(n) for n in re.findall(r"\b(\d+) (?:tested )?skills\b", page.read_text(encoding="utf-8"))}
        assert said == {count}, f"{page.name} says {sorted(said)} skills; the library has {count}"


def test_every_docs_page_has_its_own_search_description():
    import yaml

    seen = {}
    for page in sorted((ROOT / "docs").rglob("*.md")):
        text = page.read_text(encoding="utf-8")
        name = page.relative_to(ROOT / "docs").as_posix()
        assert text.startswith("---\n"), f"{name} needs front matter with a description"
        about = yaml.safe_load(text.split("---\n")[1]).get("description", "")
        assert 80 <= len(about) <= 160, f"{name}: search engines show about 160 characters, this has {len(about)}"
        assert '"' not in about, f"{name}: a double quote would end the HTML attribute early"
        assert about not in seen, f"{name} has the same description as {seen[about]}"
        seen[about] = name


def test_the_home_page_gives_the_measured_precision():
    import re

    accuracy = (ROOT / "docs" / "concepts" / "accuracy.md").read_text(encoding="utf-8")
    precision = re.search(r"\| Precision \| ([\d.]+%)", accuracy).group(1)
    assert precision in (ROOT / "docs" / "index.md").read_text(encoding="utf-8")
