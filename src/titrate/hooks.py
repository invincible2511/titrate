"""Hooks that let an AI tool call the router on each request, at zero model tokens until a skill is needed."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from second_brain.hooks import (
    MAX_NOTES,
    MEMORY_NOTICE,
    MEMORY_SEEN,
    RECALL_SECONDS,
    _start_recall,
    memory_line,
)

from . import quick
from .project import effective_packs
from .router import cache_dir, load_index, suggest, which
from .skills import content_root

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


def run(event: str | None) -> int:
    """`titrate hook claude-code [event]`: the event on stdin, the answer on stdout. Always 0."""
    if event is None:
        return quick.run()
    try:
        if event == "precompact":
            handler = precompact
        elif event == "guard":
            from .guard import claude_code as handler
        elif event == "coord":
            from .coord_hook import claude_code as handler
        elif event == "gate":
            from .gate import claude_code as handler
        else:
            return 0   # an event from a newer release: doing nothing beats blocking it
        quick.use_utf8()
        out = handler(sys.stdin.read())
        if out:
            print(out)
    except Exception:
        pass   # a hook must never block the user's request
    return 0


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


def _leave_note(cache: str) -> None:
    """Tells quick.py what the settings mean, so that it can answer the next messages. Not while recall is on: finding
    notes takes the full way."""
    from .config import chosen_packs, load_settings
    from .router import packs_mark

    try:
        mark, memory = quick.settings_mark(quick.places()[0]), load_settings(strict=True).get("memory", {})
        if isinstance(memory, dict) and memory.get("enabled") is True and memory.get("recall", True) is True:
            return
        note = json.dumps({"by": quick.__file__, "settings": mark, "root": str(content_root()), "packs": packs_mark(chosen_packs())})
        path = Path(cache, quick.NOTE)
        if not path.exists() or path.read_text(encoding="utf-8") != note:
            quick.write_private(str(path), note)
    except Exception:
        pass   # it only costs speed


def claude_code(stdin_text: str, cache: Path | None = None) -> str:
    """Claude Code UserPromptSubmit hook: short pointers to at most two skills and three notes, or nothing. When no
    skill stands out, one line may name up to three possible ones.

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
            hits, sure = suggest(load_index(cache=cache, packs=effective_packs(Path(folder))), prompt)
            _leave_note(str(cache))
        except Exception:
            hits, sure = [], True   # a broken router index must not cost the note pointers too
        lines = {MEMORY_SEEN + note[0]: memory_line(*note) for note in notes()}
        return quick.show(str(cache), session, hits, sure, lines, MEMORY_NOTICE, MAX_NOTES) if hits or lines else ""
    except Exception:
        return ""
