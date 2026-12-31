"""The guided setup: `uvx titrate-ai`, or `titrate` with no command in a terminal.

Questions go through an Asker, so tests can answer them without a terminal.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

from second_brain.look import mark, paint

from . import config
from . import install as installer
from .agents import discover as discover_agents
from .agents import listing_tokens as agent_tokens
from .ask import Asker
from .doctor import compact_tokens, detect_tools, mcp_tokens
from .router import which
from .skills import CURATED, discover, roles

ALL = "__all__"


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
    elif not installer.lasting_command():   # its folder is not on PATH; uv adds it for new terminals
        shell = subprocess.run([uv, "tool", "update-shell"], capture_output=True, encoding="utf-8", errors="replace")
        if shell.returncode and "up-to-date" not in shell.stderr:   # which it is when setup runs twice in one terminal
            out(f"Add {Path(exe).parent} to your PATH, so that the titrate command is found.")
    return exe


def say(line: str) -> None:
    """Print a line without breaking a word at the edge of the terminal; what follows lines up below its first word."""
    text = line.lstrip(" -")
    start = line[:len(line) - len(text)]
    print(textwrap.fill(text, shutil.get_terminal_size().columns - 1, initial_indent=start, subsequent_indent=" " * len(start),
                        break_long_words=False, break_on_hyphens=False) if text and "\x1b" not in line else line)


def run(ask=None, out=say, home: Path | None = None) -> int:
    home = home or Path.home()
    ask = ask or Asker()
    out(paint("Welcome to Titrate", "bold", "brand"))
    out("Skills, memory, teamwork and protection for your AI tools. Free, and it all stays on this computer.")
    out("")
    tools = [t["tool"] for t in detect_tools(home)]
    out("AI tools found: " + (", ".join(tools) if tools else "none yet"))
    out("")

    own = installer.second_brain_connections(home)
    parts = f"skills, {'' if own else 'memory, '}session sharing and overload protection"
    if not own:
        out(f"Recommended adds about {installer.RECOMMENDED_TOKENS:,} tokens to each AI session. You can switch parts off later.")
        out("")
    usual = ask.select("How would you like to set it up?", [(f"Recommended: {parts}", "recommended"),
                                                            ("Let me choose", "custom")]) == "recommended"
    if usual:
        packs, agents, memory, features = None, [], not own, installer.RECOMMENDED
        hook, mcp = installer.claude_dir(home).exists(), True
        if own:
            out(f"Titrate Second Brain already keeps your notes here ({', '.join(own)}), so Titrate leaves memory to it.")
    else:
        packs, hook, mcp, memory, features, agents = _choose(ask, out, home, own)

    exe = installer.find_executable()[0] if (hook or mcp or features) else "titrate"
    needs_command = exe is None
    steps = installer.plan(home, hook=hook, mcp=mcp, features=features, agents=agents, memory=memory)
    out("")
    out("Titrate will:")
    if needs_command:
        out(f"  - install the titrate command, and put it on your PATH: {installer.INSTALL_COMMAND}")
    for step in steps or ["connect nothing yet (no supported tools chosen)"]:
        out(f"  - {step}")
    if packs:
        out("  - save your choice of skills")
    out("  - back up each settings file it changes; titrate uninstall undoes all of this")
    if not ask.confirm("Go ahead?"):
        out("Nothing changed.")
        return 1
    if needs_command:
        exe = install_command(out)
        if exe is None:   # keep the choice of skills, so `titrate install` later only has to connect the tools
            installer.install(home, "titrate", hook=False, mcp=False, packs=packs, memory=memory)
            out("Saved your choice of skills; your AI tools are not connected yet.")
            return 2
    changes = installer.install(home, exe, hook=hook, mcp=mcp, packs=packs, features=features, agents=agents, memory=memory)
    for line in installer.report_lines(changes):
        out(f"  {line}")
    if hook:
        from .router import prepare

        prepare(exe)
    out("")
    for line in _next_steps(tools, changes, wanted=bool(hook or mcp or features or agents)):
        out(line)
    return 0


def _next_steps(found: list[str], changes: list[dict], wanted: bool) -> list[str]:
    """The end of the setup: whether it worked, what to try first, and how to come back."""
    again = "type titrate" if installer.lasting_command() else "open a new terminal and type titrate"
    if wanted and not any(c["status"] in installer.WORKS for c in changes):
        lines = [f"{mark('warn')} Your choices are saved, but no AI tool is connected yet."]
        if changes:
            return [*lines, f"The lines above say why. Then {again}."]
        opened = [tool for tool in found if tool != "VS Code"]
        if opened:
            lines.append(f"Open {' or '.join(opened)} once, so that its settings exist.")
        if "VS Code" in found:
            lines.append("VS Code needs GitHub Copilot, or the Titrate extension from its Marketplace.")
        if not found:
            lines.append("Install one, such as Claude Code or Cursor.")
        return [*lines, f"Then {again}."]
    lines, connected = [f"{mark('good')} Done."], installer.connected(changes)
    if connected:
        lines.append(f"Restart {' and '.join(filter(None, (', '.join(connected[:-1]), connected[-1])))}.")
    hints = any(c["kind"] == "hook" and c.get("event", installer.PROMPT) == installer.PROMPT and c["status"] in installer.WORKS for c in changes)
    packs = config.chosen_packs()
    if hints and (packs is None or "general" in packs):   # the pack with the skill for this
        lines.append("Try it: ask Claude Code to write a firm but polite email to your landlord about the broken heating.")
    return [*lines, f"To see how things stand, {again}."]


def _choose(ask, out, home: Path, own: list[str]) -> tuple:
    """Each part asked about on its own: (packs, hook, mcp, memory, features, agents)."""
    out("Measuring what each part costs. This takes a few seconds.")
    choices = [("All skills", ALL, True)] + [(title, value, False) for title, value in pack_choices()]
    picked = ask.checkbox("Which skills should Titrate offer?", choices)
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
    return packs, hook, mcp, memory, features, agents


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
