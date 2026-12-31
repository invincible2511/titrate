"""Questions in a terminal: arrow keys, space and enter, or typed numbers where a terminal cannot redraw its lines.

Small on purpose: the libraries for this take longer to load than everything else `titrate` does.
"""

from __future__ import annotations

import os
import shutil
import sys

from second_brain.look import mark, paint, redraws

UP, DOWN, ENTER, SPACE = "up", "down", "enter", "space"


def _windows_key() -> str:
    import msvcrt

    c = msvcrt.getwch()
    if c in ("\x00", "\xe0"):
        return {"H": UP, "P": DOWN}.get(msvcrt.getwch(), "")
    return _named(c)


def _posix_key() -> str:
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    before = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        c = os.read(fd, 1)
        if c == b"\x1b" and select.select([fd], [], [], 0.05)[0]:
            return {b"A": UP, b"B": DOWN}.get(os.read(fd, 8)[1:2], "")
        while c and c[0] >= 0xC0 and select.select([fd], [], [], 0.05)[0]:   # the rest of a letter such as é
            c += os.read(fd, 1)
            if len(c) >= 4:
                break
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, before)
    if not c:
        raise KeyboardInterrupt   # the terminal is gone
    return _named(c.decode("utf-8", "ignore"))


def _named(c: str) -> str:
    if c in ("\x03", "\x04"):   # Ctrl+C, which Windows hands over as a key, and Ctrl+D
        raise KeyboardInterrupt
    return {"\r": ENTER, "\n": ENTER, " ": SPACE, "k": UP, "j": DOWN}.get(c, c)


def key() -> str:
    return _windows_key() if os.name == "nt" else _posix_key()


def _typed(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        raise KeyboardInterrupt from None


class Asker:
    """Asks a person. Ctrl+C ends any question with KeyboardInterrupt."""

    def confirm(self, message: str, default: bool = True) -> bool:
        while True:
            said = _typed(f"{paint(message, 'bold')} {'[Y/n]' if default else '[y/N]'} ").lower()
            if said in ("", "y", "yes", "n", "no"):
                return default if not said else said[0] == "y"

    def text(self, message: str) -> str:
        return _typed(f"{paint(message, 'bold')} ")

    def select(self, message: str, choices: list[tuple[str, str]], default: str | None = None) -> str:
        at = next((i for i, (_, value) in enumerate(choices) if value == default), 0)
        if not redraws():
            return choices[self._number(message, [title for title, _ in choices], at)][1]
        return choices[self._move(message, [title for title, _ in choices], at)][1]

    def checkbox(self, message: str, choices: list[tuple[str, str, bool]]) -> list[str]:
        ticked = {i for i, (_, _, on) in enumerate(choices) if on}
        titles = [title for title, _, _ in choices]
        if redraws():
            self._move(f"{message} {paint('Space ticks, Enter goes on.', 'soft')}", titles, 0, ticked)
        else:
            self._numbers(message, titles, ticked)
        return [value for i, (_, value, _) in enumerate(choices) if i in ticked]

    @staticmethod
    def _number(message: str, titles: list[str], at: int) -> int:
        print(message)
        for i, title in enumerate(titles, 1):
            print(f"  {i}. {title}")
        while True:
            said = _typed(f"Type a number and press Enter [{at + 1}]: ")
            if not said:
                return at
            if said.isascii() and said.isdigit() and 1 <= int(said) <= len(titles):
                return int(said) - 1

    @staticmethod
    def _numbers(message: str, titles: list[str], ticked: set[int]) -> None:
        while True:
            print(message)
            for i, title in enumerate(titles):
                print(f"  {i + 1}. [{'x' if i in ticked else ' '}] {title}")
            said = _typed("Type a number to change it, or press Enter to go on: ")
            if not said:
                return
            if said.isascii() and said.isdigit() and 1 <= int(said) <= len(titles):
                ticked ^= {int(said) - 1}

    @staticmethod
    def _move(message: str, titles: list[str], at: int, ticked: set[int] | None = None) -> int:
        """The choice Enter was pressed on. With a set of ticked ones, space changes it."""
        out, drawn = sys.stdout, 0
        print(paint(message, "bold"))
        out.write("\x1b[?25l")   # no cursor while the lines move
        try:
            while True:
                size = shutil.get_terminal_size()
                shown = max(3, size.lines - 3)   # a list longer than the window scrolls
                first = min(max(0, at - shown + 1), max(0, len(titles) - shown))
                lines = []
                for i in range(first, min(first + shown, len(titles))):
                    title = titles[i] if len(titles[i]) <= size.columns - 9 else titles[i][:max(1, size.columns - 12)] + "..."
                    box = "" if ticked is None else mark("on" if i in ticked else "off") + " "
                    lines.append(f"  {paint('>', 'brand') if i == at else ' '} {box}{paint(title, 'bold') if i == at else title}")
                out.write((f"\x1b[{drawn}A" if drawn else "") + "".join(f"\r\x1b[2K{line}\n" for line in lines))
                out.flush()
                drawn, pressed = len(lines), key()
                if pressed in (UP, DOWN):
                    at = (at + (1 if pressed == DOWN else -1)) % len(titles)
                elif pressed == SPACE and ticked is not None:
                    ticked ^= {at}
                elif pressed == ENTER:
                    return at
                elif pressed.isascii() and pressed.isdigit() and 1 <= int(pressed) <= min(9, len(titles)):
                    at = int(pressed) - 1
        finally:
            out.write("\x1b[?25h")
            out.flush()
