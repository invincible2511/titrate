"""Agents from the library, written into the AI tools that support subagents: Claude Code and OpenCode.

An agent file belongs to Titrate only while the install record holds its hash. A file the user wrote, or changed
after install, is never overwritten or deleted.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .skills import SkillInfo, content_root, mine_dir, split_front_matter

TRIGGERS = ("evals", "agents")
TOOLS = ("read", "search", "edit", "shell", "web", "mcp")
NAME = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
CLAUDE_TOOLS = {"read": ["Read"], "search": ["Grep", "Glob"], "edit": ["Edit", "Write"], "shell": ["Bash"],
                "web": ["WebFetch", "WebSearch"]}
# The ones OpenCode can switch off; write and patch go with edit, for builds that switch each tool by name.
OPENCODE_TOOLS = {"edit": ("edit", "write", "patch"), "shell": ("bash",), "web": ("webfetch",)}


class Agent(SkillInfo):
    __slots__ = ("tools", "body")

    def __init__(self, name: str, description: str, tools: list[str], body: str, path: Path) -> None:
        super().__init__(name, description, "agents", path)
        self.tools, self.body = tools, body


def _read_agents(folder: Path, taken: set[str]) -> tuple[list[Agent], list[tuple[Path, str]]]:
    found, problems = [], []
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        if path.name == "README.md":
            continue
        try:
            meta, body = split_front_matter(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            problems.append((path, f"cannot be read ({exc})"))
            continue
        name, description, tools = meta.get("name"), meta.get("description"), meta.get("tools")
        unknown = [t for t in tools if t not in TOOLS] if isinstance(tools, list) else []
        if name != path.stem or not NAME.fullmatch(path.stem):
            problems.append((path, "its name must match its file name, in lowercase words joined by hyphens"))
        elif unknown:
            problems.append((path, f"unknown tool {unknown[0]}; use {', '.join(TOOLS)}"))
        elif name in taken:
            problems.append((path, f"a library agent is already called {name}"))
        elif not (isinstance(description, str) and description.strip() and isinstance(tools, list)):
            problems.append((path, "it needs a description and a list of tools"))
        else:
            found.append(Agent(name, description.strip(), [str(t) for t in tools], body.strip(), path))
            taken = taken | {name}
    return found, problems


def discover(root: Path | None = None, mine: bool | None = None) -> list[Agent]:
    """The library's agents by name, then the user's own (unless mine is False; by default only when root is the
    bundled library). A file that cannot be used is left out; mine_problems says why."""
    mine = root is None if mine is None else mine
    found = _read_agents((root or content_root()) / "agents", set())[0]
    return found + (_read_agents(mine_dir() / "agents", {a.name for a in found})[0] if mine else [])


def mine_problems() -> list[tuple[Path, str]]:
    """The user's own skills and agents that are left out, each with why."""
    from .skills import discover as skills
    from .skills import mine_skills

    library = {s.name for s in skills(mine=False)}
    return mine_skills(library)[1] + _read_agents(mine_dir() / "agents", {a.name for a in discover(mine=False)})[1]


def load_examples(root: Path | None = None) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(requests that should pick each agent, near misses that should not), from the library's agent trigger cases."""
    import yaml

    should, should_not = {}, {}
    for path in sorted((root or content_root()).joinpath(*TRIGGERS).glob("*.yml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            continue
        if isinstance(data, dict) and isinstance(data.get("agent"), str):
            should[data["agent"]] = [s for s in data.get("should_trigger") or [] if isinstance(s, str)]
            should_not[data["agent"]] = [s for s in data.get("should_not_trigger") or [] if isinstance(s, str)]
    return should, should_not


def render(agent: Agent, tool: str) -> str:
    """The agent file in the format the tool reads."""
    if tool == "Claude Code":
        # MCP tools have no fixed names, so an agent that needs them gets every tool, as when tools is left out.
        tools = ", ".join(t for key in agent.tools for t in CLAUDE_TOOLS.get(key, []))
        head = f"name: {agent.name}\ndescription: {json.dumps(agent.description, ensure_ascii=False)}"
        head += "" if "mcp" in agent.tools else f"\ntools: {tools}"
    else:
        off = [f"  {name}: false" for key, names in OPENCODE_TOOLS.items() if key not in agent.tools for name in names]
        head = f"description: {json.dumps(agent.description, ensure_ascii=False)}\nmode: subagent" + ("\ntools:\n" + "\n".join(off) if off else "")
    return f"---\n{head}\n---\n\n{agent.body}\n"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def listing_tokens(agents: list[Agent]) -> int:
    """What a tool pays every session to list these agents for the model to choose from."""
    from .doctor import tokens

    return sum(tokens(f"- {a.name}: {a.description}") for a in agents)
