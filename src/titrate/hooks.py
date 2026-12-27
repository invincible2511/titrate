"""Hooks that let an AI tool call the router on each request, at zero model tokens until a skill is needed."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from second_brain.hooks import (
    MAX_NOTES,
    MEMORY_NOTICE,
    MEMORY_SEEN,
    RECALL_SECONDS,
    _remember,
    _start_recall,
    memory_line,
)

from .project import effective_packs
from .router import cache_dir, load_index, route, which

KEEP = """Compaction instructions from Titrate. Keep these in the summary, exactly where quoted:
1. Every decision, approval and constraint the user gave in this session, quoted, and whether it was one-off or standing.
2. Questions put to the user: which are answered (with the answer) and which are still open.
3. The current task, the branch and the exact next step.
4. Paths of files created or changed, and any backups taken.
5. Background jobs or agents started, still running or stopped, and anything to run again.
6. Test results and review state: what was checked and the last result.
7. For each decision made here: the options, the choice and why.
Drop tool output and file contents that can be read again; keep dead ends to one line each."""
KEEP_CHARS = 9500   # Claude Code takes up to 10,000 characters from a PreCompact hook


def _branch(folder: str) -> str:
    import subprocess  # here, so the prompt hook never pays for it

    try:
        run = subprocess.run([which("git") or "", "-C", folder, "branch", "--show-current"], capture_output=True, text=True,
                             timeout=3, stdin=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    return " ".join(run.stdout.split())[:200] if run.returncode == 0 else ""


def precompact(stdin_text: str) -> str:
    """Claude Code PreCompact hook: what the compaction summary must keep, as plain text Claude Code adds to its
    instructions. Never raises: exit 2 would block compaction."""
    facts = []
    try:
        data = json.loads(stdin_text) if stdin_text.strip() else {}
        cwd = data.get("cwd") if isinstance(data, dict) else None
        folder = cwd if isinstance(cwd, str) and cwd else os.getcwd()
        facts.append(f"- folder: {folder[:1000]}")
        branch = _branch(folder)
        if branch:
            facts.append(f"- git branch: {branch}")
    except (ValueError, OSError):   # bad input or a deleted working folder: the instructions still go out
        pass
    if not facts:
        return KEEP
    return (KEEP + "\nFacts at compaction time:\n" + "\n".join(facts))[:KEEP_CHARS]


def claude_code(stdin_text: str, cache: Path | None = None) -> str:
    """Claude Code UserPromptSubmit hook: short pointers to at most two skills and three notes, or nothing.

    Never raises: a router or memory problem must not block the user's request. A skill or note is suggested at most
    once per session, because the pointer stays in context after the first time. Paths are absolute so the model's
    file tools can open them directly.
    """
    started = time.monotonic()
    try:
        data = json.loads(stdin_text)
        prompt, session = data.get("prompt") or "", str(data.get("session_id") or "")
        if not prompt or "<task-notification>" in prompt[:200]:
            return ""
        cache = cache or cache_dir()
        cwd = data.get("cwd")   # the session's folder, which may differ from the hook process's
        folder = cwd if isinstance(cwd, str) and cwd else os.getcwd()
        try:
            notes = _start_recall(prompt, folder, started + RECALL_SECONDS)
        except Exception:
            notes = list
        try:
            hits = route(load_index(cache=cache, packs=effective_packs(Path(folder))), prompt)
        except Exception:
            hits = []   # a broken router index must not cost the note pointers too
        by_key = {MEMORY_SEEN + note[0]: note for note in notes()}
        if not hits and not by_key:
            return ""

        def choose(seen: set[str]) -> list[str]:
            return [h.name for h in hits if h.name not in seen] + [k for k in by_key if k not in seen][:MAX_NOTES]

        fresh = set(_remember(cache, session, choose))
        lines = [f"[skills] {h.name}: {h.summary.rstrip('.')}. Read {h.path} if it applies."
                 for h in hits if h.name in fresh]
        pointers = [memory_line(*note) for key, note in by_key.items() if key in fresh]
        lines += [MEMORY_NOTICE, *pointers] if pointers else []
        if not lines:
            return ""
        return json.dumps(
            {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "\n".join(lines)}}
        )
    except Exception:
        return ""
