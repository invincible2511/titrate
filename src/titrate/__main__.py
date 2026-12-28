"""Where the `titrate` command starts. An AI tool runs a hook on every message, so hooks skip the full command line,
whose parser and imports would add to the wait each time."""

from __future__ import annotations

import sys


def main() -> int:
    if sys.argv[1:3] == ["hook", "claude-code"] and len(sys.argv) <= 4 and not sys.argv[-1].startswith("-"):
        from .hooks import run

        return run(sys.argv[3] if len(sys.argv) == 4 else None)
    from .cli import main as command_line

    return command_line()


if __name__ == "__main__":
    sys.exit(main())
