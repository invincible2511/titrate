"""The Claude Code plugin runs the published package, so it must always point at a release that exists."""

import json
import re
import tomllib
from pathlib import Path

from titrate.install import HOOK_ARGS

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "titrate"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def release(text: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.match(r"\d+(\.\d+)*", text).group(0).split("."))


def pins() -> list[str]:
    hooks = [h for g in load(PLUGIN / "hooks" / "hooks.json")["hooks"]["UserPromptSubmit"] for h in g["hooks"]]
    servers = load(PLUGIN / ".mcp.json")["mcpServers"].values()
    return [a for entry in [*hooks, *servers] for a in entry["args"] if a.startswith("titrate-ai")]


def test_marketplace_lists_the_plugin_under_its_own_name():
    entry = load(ROOT / ".claude-plugin" / "marketplace.json")["plugins"][0]
    assert entry["name"] == load(PLUGIN / ".claude-plugin" / "plugin.json")["name"] == "titrate"
    assert entry["source"] == "./plugins/titrate"


def test_every_command_pins_the_plugin_version():
    version = load(PLUGIN / ".claude-plugin" / "plugin.json")["version"]
    assert pins() == [f"titrate-ai[mcp]=={version}"] * 2


def test_the_plugin_points_at_a_published_release():
    # The marketplace is read from main, so the plugin keeps the last release on PyPI: through development, and in the
    # release commit too, until a follow-up commit moves it once the new version is published.
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    plugin = load(PLUGIN / ".claude-plugin" / "plugin.json")["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", plugin)
    assert release(plugin) < release(package) if "dev" in package else release(plugin) <= release(package)


def test_the_docs_run_the_same_release_as_the_plugin():
    version = load(PLUGIN / ".claude-plugin" / "plugin.json")["version"]
    docs = (ROOT / "docs" / "how-to" / "connect-claude-code.md").read_text(encoding="utf-8")
    assert re.findall(r"titrate-ai(?:\[mcp\])?==([\d.]+)", docs) == [version]


def test_the_hook_runs_the_same_command_as_titrate_install():
    hook = load(PLUGIN / "hooks" / "hooks.json")["hooks"]["UserPromptSubmit"][0]["hooks"][0]
    assert hook["command"] == "uvx" and hook["args"][-len(HOOK_ARGS):] == HOOK_ARGS
