"""The npm launcher runs the titrate-ai release of its own version, so the two versions must move together."""

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = json.loads((ROOT / "npm" / "package.json").read_text(encoding="utf-8"))


def test_the_launcher_has_the_package_version_without_any_dev_suffix():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert PACKAGE["version"] == re.match(r"\d+\.\d+\.\d+", version).group(0)


def test_the_launcher_ships_only_its_script():
    assert PACKAGE["name"] == "titrate-ai" and PACKAGE["bin"] == {"titrate": "bin/titrate.js"}
    assert PACKAGE["files"] == ["bin"] and not PACKAGE.get("dependencies")
    assert (ROOT / "npm" / "bin" / "titrate.js").read_text(encoding="utf-8").startswith("#!/usr/bin/env node")
