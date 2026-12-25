"""The npm launcher is one script; tests/test_release.py checks its version moves with the package's."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = json.loads((ROOT / "npm" / "package.json").read_text(encoding="utf-8"))


def test_the_launcher_ships_only_its_script():
    assert PACKAGE["name"] == "titrate-ai" and PACKAGE["bin"] == {"titrate": "bin/titrate.js"}
    assert PACKAGE["files"] == ["bin"] and not PACKAGE.get("dependencies")
    assert (ROOT / "npm" / "bin" / "titrate.js").read_text(encoding="utf-8").startswith("#!/usr/bin/env node")
