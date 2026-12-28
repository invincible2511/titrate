"""Where the `titrate` command starts. An AI tool runs a hook on every message, so hooks skip the full command line,
whose parser and imports would add to the wait each time."""

from __future__ import annotations

import sys


def main() -> int:
    args = sys.argv[1:]
    if args[:2] == ["hook", "claude-code"] and not {"-h", "--help"} & set(args):
        if len(args) == 2:   # the hook on every message
            from .quick import run as answer

            return answer()
        from .hooks import run

        # more words come from a newer release; the full command line would refuse them, which blocks the request
        return run(args[2])
    from .cli import main as command_line

    return command_line()


if __name__ == "__main__":
    sys.exit(main())
