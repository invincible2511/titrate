"""What `titrate` shows on its own: how things stand in plain words, and a short menu."""

from __future__ import annotations

from pathlib import Path

from second_brain.look import mark, paint

from . import config
from .ask import Asker


def is_set_up() -> bool:
    """Whether setup has nothing left to do here: Titrate is connected, or it was set up and there is no AI tool to connect."""
    from .doctor import detect_connections
    from .install import connectable

    return (bool(config.load_manifest().get("changes")) or any(detect_connections(Path.home()).values())
            or config.settings_path().exists() and not connectable(Path.home()))


def _tools() -> list[str]:
    from .doctor import detect_connections

    found = [name for name, on in detect_connections(Path.home()).items() if on]
    kinds = (" compaction hook", " coord hooks", " gate hooks", " guard hook", " plugin", " hook", " MCP")
    names = []
    for name in found:
        for kind in kinds:
            name = name.removesuffix(kind)
        names.append(name.replace(" (Copilot)", ""))
    return list(dict.fromkeys(names))


def _facts() -> list[tuple[str, bool, str]]:
    """(name, whether it is on, what to say)."""
    from . import coord, gate
    from .skills import content_root

    settings = config.load_settings()
    memory = settings.get("memory")
    skills = sum(1 for part in ("skills", "curated") for _ in (content_root() / part).rglob("SKILL.md"))
    facts = [("Skills", True, f"{skills} ready")]
    facts.append(("Memory", isinstance(memory, dict) and memory.get("enabled") is True, ""))
    if coord.enabled():
        try:
            here = coord.overview(coord._key(Path.cwd()))
            n = len(here["sessions"])
            said = "paused in this folder" if here["paused"] else f"{n} AI session{'s' * (n != 1)} at work in this folder"
        except (coord.CoordError, OSError) as exc:
            said = str(exc)
        facts.append(("Session sharing", True, said))
    else:
        facts.append(("Session sharing", False, ""))
    facts.append(("Overload protection", gate.enabled(), ""))
    return facts


def show(out=print) -> None:
    import titrate

    from .install import connectable

    tools = _tools()
    missing = ("Not connected to an AI tool yet. Choose Change setup." if connectable(Path.home()) else
               "No AI tool to connect yet. Open yours once, or install one such as Claude Code or Cursor. Then type titrate again.")
    out("")
    out(f"  {paint('Titrate', 'bold', 'brand')} {paint(titrate.__version__, 'soft')}")
    out(f"  {mark('good')} Connected to {', '.join(tools)}" if tools else
        f"  {mark('warn')} {missing}")
    out("")
    facts = _facts()
    width = max(len(name) for name, _, _ in facts)
    for name, on, said in facts:
        out(f"  {mark('on' if on else 'off')} {name:<{width}}  {said or ('on' if on else paint('off', 'soft'))}")
    out("")


def run(commands: dict, ask=None, out=print) -> int:
    """commands: what each choice runs, by name; the command line owns them."""
    ask = ask or Asker()
    show(out)
    choices = [("Open the dashboard", "dashboard"), ("Find a skill for a task", "find"), ("Change setup", "setup"),
               ("Check for problems", "doctor"), ("Update Titrate", "update"), ("Quit", "quit")]
    last = None
    while True:
        try:
            choice = ask.select("What would you like to do?", choices, default=last)
            if choice == "quit":
                return 0
            if choice == "find":
                words = ask.text("What do you want to do?")
                if words:
                    commands["find"](words)
            else:
                commands[choice]()
        except KeyboardInterrupt:
            out("")
            return 0
        if choice in ("dashboard", "update"):   # a program that was just replaced should not go on
            return 0
        last = choice
        out("")
