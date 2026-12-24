"""Check a commit message: a Conventional Commits header, short enough to read in a log, with no hidden characters.

    python tools/check_commit.py <message file>     # what the commit-msg hook runs
    git config core.hooksPath .githooks            # opt in, once per clone

Merge, revert, reapply, fixup and squash messages that git writes itself are left alone.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

TYPES = ("feat", "fix", "docs", "ci", "chore", "refactor", "test", "perf", "build", "revert", "style")
HEADER_RE = re.compile(rf"^(?:{'|'.join(TYPES)})(?:\([^()\s]+\))?!?: \S.*$")
MAX_HEADER = 72
# Characters that can hide or reorder text: zero-width, bidirectional controls and the byte order mark.
HIDDEN_RE = re.compile("[\\u200b-\\u200f\\u202a-\\u202e\\u2066-\\u2069\\ufeff]")
GIT_WRITTEN = ("Merge ", "Revert \"", "Reapply \"", "fixup! ", "squash! ", "amend! ")
# With `git commit -v` the hook sees the diff below this line; git drops it, and so does the check.
SCISSORS = "------------------------ >8 ------------------------"


def problems(message: str) -> list[str]:
    lines = []
    for line in message.splitlines():
        if line.startswith("#") and line.endswith(SCISSORS):
            break
        if not line.startswith("#"):   # git's own comment lines
            lines.append(line)
    while lines and not lines[0].strip():
        lines.pop(0)
    header = lines[0] if lines else ""
    if header.startswith(GIT_WRITTEN):
        return []
    found = []
    if not HEADER_RE.match(header):
        found.append(f"the first line should look like 'type(scope): summary', with type one of {', '.join(TYPES)}")
    if len(header) > MAX_HEADER:
        found.append(f"the first line has {len(header)} characters; keep it to {MAX_HEADER}")
    if header.endswith("."):
        found.append("the first line should not end with a full stop")
    if len(lines) > 1 and lines[1].strip():
        found.append("leave a blank line after the first line")
    if HIDDEN_RE.search("\n".join(lines)):
        found.append("the message contains hidden characters (zero-width or text-direction controls)")
    return found


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    found = problems(Path(args[0]).read_text(encoding="utf-8", errors="replace"))
    for problem in found:
        print(f"commit message: {problem}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
