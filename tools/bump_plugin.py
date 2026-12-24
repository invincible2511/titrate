"""Point the Claude Code plugin, and the docs command that matches it, at a published titrate-ai release.

    python tools/bump_plugin.py 0.6.0

Run by the release workflow once PyPI has the version; tests/test_plugin.py checks the result.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "titrate"
# Each file and the pattern whose version part is replaced.
TARGETS = {
    PLUGIN / ".claude-plugin" / "plugin.json": r'("version": ")[\d.]+(")',
    PLUGIN / "hooks" / "hooks.json": r"(titrate-ai\[mcp\]==)[\d.]+()",
    PLUGIN / ".mcp.json": r"(titrate-ai\[mcp\]==)[\d.]+()",
    ROOT / "docs" / "how-to" / "connect-claude-code.md": r"(titrate-ai==)[\d.]+()",
}


def bump(version: str) -> list[Path]:
    """Rewrite every pin to `version`; returns the files that changed. Raises ValueError if a pin is missing."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"not a release version: {version}")
    updates = {}
    for path, pattern in TARGETS.items():   # every file is checked before any is written
        text = path.read_text(encoding="utf-8")
        new, count = re.subn(pattern, rf"\g<1>{version}\g<2>", text)
        if not count:
            raise ValueError(f"no version pin found in {path.relative_to(ROOT)}")
        if new != text:
            updates[path] = new
    for path, new in updates.items():
        path.write_text(new, encoding="utf-8", newline="\n")
    return list(updates)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        changed = bump(args[0])
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for path in changed:
        print(f"updated {path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
