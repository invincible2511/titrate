"""Where the `titrate` command starts. An AI tool runs a hook on every message, so hooks skip the full command line,
whose parser and imports would add to the wait each time."""

from __future__ import annotations

import sys

STEP_ASIDE = 6.0   # seconds; Claude Code stops these hooks after 10, and starting Python takes some of that


def _end_in_time(seconds: float) -> None:
    """On an overloaded computer the message goes on without the hook. Files are replaced whole and the system lets go of
    locks, so ending at any point leaves nothing broken. `_thread`, because threading takes time to load."""
    import _thread
    import os
    import time

    from . import match

    def end() -> None:
        time.sleep(seconds)
        while match.building:   # cut off, it would start again with every message and never be ready
            time.sleep(0.1)
        os._exit(0)

    _thread.start_new_thread(end, ())


def main() -> int:
    args = sys.argv[1:]
    if args[:2] == ["hook", "claude-code"] and not {"-h", "--help"} & set(args):
        if args[2:] in ([], ["coord"]):   # the gate may wait for room, and nobody types while a session is compacted
            _end_in_time(STEP_ASIDE)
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
