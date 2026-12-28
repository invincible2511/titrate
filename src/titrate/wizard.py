"""The guided setup: `uvx titrate-ai`, or `titrate` with no command in a terminal.

Questions go through an Asker, so tests can answer them without a terminal. The real Asker uses questionary,
which is imported only here: the router hook never pays for it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import config
from . import install as installer
from .agents import discover as discover_agents
from .agents import listing_tokens as agent_tokens
from .doctor import compact_tokens, detect_tools, mcp_tokens
from .router import which
from .skills import CURATED, discover, roles

ALL = "__all__"


class Asker:
    """Arrow-key questions in a terminal."""

    def __init__(self) -> None:
        import questionary

        self.q = questionary

    def confirm(self, message: str, default: bool = True) -> bool:
        answer = self.q.confirm(message, default=default).ask()
        if answer is None:
            raise KeyboardInterrupt
        return answer

    def select(self, message: str, choices: list[tuple[str, str]], default: str | None = None) -> str:
        options = [self.q.Choice(title, value=value) for title, value in choices]
        answer = self.q.select(message, choices=options, default=default).ask()
        if answer is None:
            raise KeyboardInterrupt
        return answer

    def checkbox(self, message: str, choices: list[tuple[str, str, bool]]) -> list[str]:
        options = [self.q.Choice(title, value=value, checked=checked) for title, value, checked in choices]
        answer = self.q.checkbox(message, choices=options).ask()
        if answer is None:
            raise KeyboardInterrupt
        return answer


def pack_choices() -> list[tuple[str, str]]:
    counts: dict[str, int] = {}
    for s in discover(mine=False):   # your own skills are in every pack choice, so they are not one to pick
        counts[s.group] = counts.get(s.group, 0) + 1
    titles = {r["id"]: r.get("title", r["id"]) for r in roles()}
    titles[CURATED] = "Curated developer skills"
    return [(f"{titles.get(g, g)} ({n})", g) for g, n in counts.items()]


def install_command(out) -> str | None:
    """Install a lasting `titrate` command with uv. Only called after the user confirmed the plan."""
    uv = which("uv")
    result = subprocess.run([uv, "tool", "install", "titrate-ai"], text=True) if uv else None
    if result is None or result.returncode != 0:
        out(f"Could not install the titrate command. Run this yourself, then `titrate install`: {installer.INSTALL_COMMAND}")
        return None
    exe, reason = installer.find_executable()
    if not exe:
        out(f"Installed, but {reason}. Open a new terminal (or run `uv tool update-shell`), then run `titrate install`.")
    return exe


def run(ask=None, out=print, home: Path | None = None) -> int:
    home = home or Path.home()
    ask = ask or Asker()
    out("Titrate: exactly enough context for your AI tools.")
    out("")
    tools = [t["tool"] for t in detect_tools(home)]
    out("AI tools found: " + (", ".join(tools) if tools else "none"))
    out("")

    choices = [("All skills", ALL, True)] + [(title, value, False) for title, value in pack_choices()]
    picked = ask.checkbox("Which skills should Titrate offer? (space to tick, enter to go on)", choices)
    while not picked:
        out("Pick at least one, or All skills.")
        picked = ask.checkbox("Which skills should Titrate offer?", choices)
    packs = installer.ALL_SKILLS if ALL in picked else picked

    has_claude = installer.claude_dir(home).exists()
    connect = []
    if has_claude:
        connect.append(("Automatic hints in Claude Code (router hook, 0 tokens until a skill fits)", "hook", True))
        connect.append((f"Keep decisions and the next step when Claude Code compacts a session (about {compact_tokens()}"
                        " tokens per compaction)", "compact", False))
        connect.append(("Warn when two Claude Code sessions work on the same files (0 tokens while you run one)",
                        "coord", False))
        connect.append(("Hold heavy commands back while this computer is short of memory (0 tokens until one is held back)",
                        "gate", False))
    every = discover_agents() if installer.agent_targets(home) else []
    if every:
        connect.append((f"{len(every)} specialist agents for Claude Code and OpenCode, such as a code reviewer and a "
                        f"debugger (about {agent_tokens(every)} tokens per session)", "agents", False))
    skills_cost = mcp_tokens() or 300
    connect.append((f"MCP server for your MCP tools (about {skills_cost} tokens per session)", "mcp", True))
    own = installer.second_brain_connections(home)
    table = config.load_settings().get("memory")
    enabled = table.get("enabled") if isinstance(table, dict) else None
    if own and enabled:
        out(installer.TWICE.format(", ".join(own)))
        out("")
    elif own:   # its notes and tools would come twice
        out(f"Titrate Second Brain already keeps your notes here ({', '.join(own)}), so Titrate leaves memory to it.")
        out("")
    else:
        connect.append((f"Memory: your own notes, found again by all your AI tools and kept on this computer (about "
                        f"{(mcp_tokens(memory=True) or 970) - skills_cost} tokens per session, through the MCP server)", "memory", enabled is not False))
    chosen = ask.checkbox("How should Titrate connect?", connect)
    memory = "memory" in chosen
    hook, mcp = "hook" in chosen, "mcp" in chosen or memory
    features = tuple(f for f in installer.FEATURES if f in chosen)
    agents = every if "agents" in chosen else []

    exe, reason = installer.find_executable() if (hook or mcp or features) else ("titrate", "")
    needs_command = exe is None
    steps = installer.plan(home, hook=hook, mcp=mcp, features=features, agents=agents, memory=memory)
    out("")
    out("Titrate will:")
    if needs_command:
        out(f"  - install a lasting titrate command ({reason}): {installer.INSTALL_COMMAND}")
    for step in steps or ["connect nothing yet (no supported tools chosen)"]:
        out(f"  - {step}")
    out("  - save your choice of skills")
    if not ask.confirm("Go ahead?"):
        out("Nothing changed.")
        return 1
    if needs_command:
        exe = install_command(out)
        if exe is None:   # keep the choice of skills, so `titrate install` later only has to connect the tools
            installer.install(home, "titrate", hook=False, mcp=False, packs=packs, memory=memory)
            out("Saved your choice of skills; your AI tools are not connected yet.")
            return 2
    for line in installer.report_lines(installer.install(home, exe, hook=hook, mcp=mcp, packs=packs, features=features,
                                                          agents=agents, memory=memory)):
        out(f"  {line}")
    if hook:
        from .router import prepare

        prepare(exe)
    out("")
    out("Done. Check any time with: titrate doctor")
    return 0


def choose_uninstall(ask=None, notes: tuple[int, str] | None = None) -> str | None:
    """'keep', 'delete' (confirmed) or 'delete-notes', or None when the user backs out.

    notes: (count, folder) of memory notes uninstall could delete; they get their own question, kept by default.
    """
    ask = ask or Asker()
    choice = ask.select("Uninstall Titrate. What about your settings and data (chosen packs, connections)?",
                        [("Keep my data, remove Titrate only", "keep"), ("Delete my settings and data", "delete")],
                        default="keep")
    if choice == "delete" and not ask.confirm("Delete your settings and data? This cannot be undone.", default=False):
        return None
    if choice == "delete" and notes and ask.confirm(
            f"Also delete your {notes[0]} memory note{'s' * (notes[0] != 1)} in {notes[1]}? This cannot be undone.", default=False):
        return "delete-notes"
    return choice


def interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()
