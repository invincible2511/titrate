import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_command_reference_matches_the_code():
    sys.path.insert(0, str(ROOT / "tools"))
    import build_cli_docs

    page = (ROOT / "docs" / "reference" / "cli.md").read_text(encoding="utf-8")
    assert page == build_cli_docs.render(), "run: python tools/build_cli_docs.py"


def test_every_docs_page_is_in_the_navigation():
    import re

    nav = set(re.findall(r"slug: '([^']+)'", (ROOT / "web" / "site.mjs").read_text(encoding="utf-8")))
    pages = {p.relative_to(ROOT / "docs").with_suffix("").as_posix() for p in (ROOT / "docs").rglob("*.md")}
    assert {re.sub(r"/index$", "", p) for p in pages - {"index"}} == nav


def test_the_support_page_lists_every_tool_titrate_install_connects(tmp_path):
    from titrate.install import mcp_targets

    page = (Path(__file__).resolve().parent.parent / "docs" / "reference" / "support.md").read_text(encoding="utf-8")
    tools = {t["tool"] for t in mcp_targets(tmp_path, "titrate")} | {"Claude Code", "Codex"}
    assert all(f"| {tool.replace('(Copilot)', '(GitHub Copilot)')} |" in page for tool in tools)


def test_pages_give_the_real_number_of_skills():
    import re

    from titrate.skills import discover

    count = len(discover())
    top = ROOT / "web" / "src" / "home" / "Top.astro"
    docs = ROOT / "docs"
    for page in (ROOT / "README.md", docs / "index.md", docs / "concepts" / "tokens.md", docs / "comparison.md",
                 docs / "how-to" / "check-costs.md", docs / "assets" / "how-it-works.svg", top):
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


def test_the_home_page_shows_the_measured_token_costs():
    import re

    top = (ROOT / "web" / "src" / "home" / "Top.astro").read_text(encoding="utf-8")
    listing, tools, hook = (int(n) for n in re.findall(r"tokens: (\d+) }", top))
    page = (ROOT / "docs" / "concepts" / "tokens.md").read_text(encoding="utf-8")
    assert f"about {listing:,} tokens" in page and f"| about {tools} |" in page and hook == 0


def test_the_home_page_and_the_readme_install_the_same_way():
    import re

    top = (ROOT / "web" / "src" / "home" / "Top.astro").read_text(encoding="utf-8")
    raw = re.search(r"const raw = '(.+)'", top).group(1)
    lines = [line.replace("${raw}", raw) for line in re.findall(r"code: `(.+)` }", top)]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert len(lines) == 2 and all(f"\n{line}\n" in readme for line in lines)


def test_the_example_on_the_home_page_gives_real_answers():
    import json

    from titrate.router import build_index, load_examples, route
    from titrate.skills import content_root, discover

    index = build_index(discover(mine=False), load_examples(content_root()))
    for example in json.loads((ROOT / "web" / "src" / "home" / "demo.json").read_text(encoding="utf-8")):
        hits = route(index, example["ask"])
        assert (hits[0].name if hits else None) == example["skill"], example["ask"]


def test_every_command_is_explained_in_a_guide():
    """The command reference is generated; this reminds us to write the guide when a new command arrives."""
    import re

    commands = re.findall(r"^\| \[`(titrate [a-z-]+)`\]", (ROOT / "docs" / "reference" / "cli.md").read_text(encoding="utf-8"), re.M)
    guides = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "docs").rglob("*.md")
                       if "reference" not in p.parts and "project" not in p.parts)
    commands.remove("titrate hook")   # AI tools run it, people do not
    assert commands and [c for c in commands if not re.search(rf"\b{c}\b", guides)] == []
