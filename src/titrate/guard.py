"""Guard: stop Claude Code running a shell command that matches one of your rules or the project's.

Rules live in a [guard] table, in your settings and in a project's titrate.toml. Each key names a rule; the value is
a phrase, or a list of phrases that must all appear in the command:

    [guard]
    terraform-in-prod = ["terraform apply", "prod"]
    no-force-push = ["git push", "--force"]

Matching ignores case and runs of spaces. Phrases, not regular expressions, so a rule can never make a command hang.
Project rules add to yours and can never remove them. Anything that goes wrong lets the command through: the guard is
a safety net for mistakes, not a security boundary.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

MAX_RULES = 64
MAX_PHRASES = 8
MAX_NAME = 64
MIN_PHRASE = 3   # a one-letter typo in a project file must not stop every command
MAX_PHRASE = 200
SHELL_TOOLS = ("Bash", "PowerShell")

Rule = tuple[str, tuple[str, ...], str]   # name, phrases, where it came from


def _normal(text: str) -> str:
    return " ".join(text.lower().split())


def parse(table, where: str = "your settings") -> tuple[list[Rule], list[str]]:
    """(the rules, a problem for each one dropped)."""
    if table is None:
        return [], []
    if not isinstance(table, dict):
        return [], [f"guard in {where} must be a table of rules"]
    rules, problems = [], []
    if len(table) > MAX_RULES:
        problems.append(f"guard in {where}: only the first {MAX_RULES} rules are used")
    for name, value in list(table.items())[:MAX_RULES]:
        if not (isinstance(name, str) and name.isprintable() and 0 < len(name) <= MAX_NAME):
            problems.append(f"guard in {where}: a rule name must be printable and up to {MAX_NAME} characters")
            continue
        phrases = [value] if isinstance(value, str) else value
        if not (isinstance(phrases, list) and 0 < len(phrases) <= MAX_PHRASES
                and all(isinstance(p, str) and MIN_PHRASE <= len(_normal(p)) <= MAX_PHRASE for p in phrases)):
            problems.append(f"guard.{name!r} in {where}: use a phrase of {MIN_PHRASE} to {MAX_PHRASE} characters, or a list of "
                            f"up to {MAX_PHRASES} of them")
            continue
        rules.append((name, tuple(_normal(p) for p in phrases), where))
    return rules, problems


def rules_for(folder: Path) -> tuple[list[Rule], list[str]]:
    """Your rules, then those of the project that folder is in. A broken project file never costs your own rules."""
    from .config import load_settings

    rules, problems = parse(load_settings().get("guard"))
    try:
        from .project import find_project, read_project

        path = find_project(folder)
        if path:
            more, extra = parse(read_project(path).get("guard"), "the project's titrate.toml")
            rules += more
            problems += extra
    except Exception as exc:   # an unreadable project file, for example
        problems.append(f"guard in the project's titrate.toml could not be read ({type(exc).__name__})")
    return rules, problems


def blocking(command: str, rules: list[Rule]) -> Rule | None:
    text = _normal(command)
    return next((rule for rule in rules if all(p in text for p in rule[1])), None)


def claude_code(stdin_text: str) -> str:
    """Claude Code PreToolUse hook for shell tools: a deny decision when a rule matches, otherwise nothing. Never
    raises."""
    try:
        data = json.loads(stdin_text)
        tool_input = data.get("tool_input") if data.get("tool_name") in SHELL_TOOLS else None
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        if not isinstance(command, str) or not command.strip():
            return ""
        cwd = data.get("cwd")
        hit = blocking(command, rules_for(Path(cwd if isinstance(cwd, str) and cwd else os.getcwd()))[0])
        if not hit:
            return ""
        name, _, where = hit
        reason = (f"Titrate guard rule {name!r} from {where} blocks this command. If it is really needed, ask the user "
                  "to run it themselves.")
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                  "permissionDecisionReason": reason}})
    except Exception:
        return ""
