"""What a person calls an AI session: the title its tool gave it, or else the tool and when it started.

Titles are written from the chat, so they are for the user's eyes: the hooks and the MCP tools never pass one to
another session. Claude Code's record of them is not documented, so nothing here may depend on finding one.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .redact import redact
from .router import network_path

TAIL = 256 * 1024   # Claude Code repeats the title as the file grows, so the end is enough
MAX_TITLE = 80
TOOLS = {"claude-code": "Claude Code", "claude": "Claude Code", "opencode": "OpenCode", "codex": "Codex",
         "codex-mcp-client": "Codex", "cursor": "Cursor", "cursor-vscode": "Cursor", "windsurf": "Windsurf",
         "gemini-cli": "Gemini CLI", "cli": "Terminal session", "mcp": "AI session"}


def read(transcript) -> str:
    """The title in a Claude Code session file: the user's own, from /rename, before the one Claude Code chose."""
    if not isinstance(transcript, str) or not transcript.endswith(".jsonl"):
        return ""
    try:
        path = Path(transcript)
        if not path.is_absolute() or network_path(path) or not path.is_file():
            return ""
        with open(path, "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - TAIL))
            lines = f.read(TAIL).split(b"\n")
    except (OSError, ValueError):
        return ""
    found = {}
    for line in reversed(lines):
        for kind, field in (("custom-title", "customTitle"), ("ai-title", "aiTitle")):
            if kind not in found and len(line) < 4000 and f'"{kind}"'.encode() in line:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict) and entry.get("type") == kind and isinstance(entry.get(field), str):
                    found[kind] = tidy(entry[field])
        if "custom-title" in found:
            break
    return found.get("custom-title") or found.get("ai-title") or ""


def tidy(text) -> str:
    """One short line without control characters or secrets."""
    if not isinstance(text, str):
        return ""
    line = redact(" ".join("".join(c if c.isprintable() else " " for c in text).split()))[0]
    return line if len(line) <= MAX_TITLE else line[:MAX_TITLE - 3].rstrip() + "..."


def tool_name(tool: str) -> str:
    return TOOLS.get(tool) or tool.replace("-", " ").capitalize()


def fallback(tool: str, started: float) -> str:
    then, now = time.localtime(started), time.localtime()
    day = "" if then[:3] == now[:3] else f"{then.tm_mday} {time.strftime('%b', then)} "
    return f"{tool_name(tool)}, started {day}{time.strftime('%H:%M', then)}"


def distinct(labels: dict[str, str]) -> dict[str, str]:
    """The same labels, with the short name added where two sessions would otherwise read the same."""
    count: dict[str, int] = {}
    for label in labels.values():
        count[label.casefold()] = count.get(label.casefold(), 0) + 1
    return {name: f"{label} ({name})" if count[label.casefold()] > 1 else label for name, label in labels.items()}
