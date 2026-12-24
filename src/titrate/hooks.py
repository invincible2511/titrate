"""Hooks that let an AI tool call the router on each request, at zero model tokens until a skill is needed."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from .project import effective_packs
from .router import cache_dir, load_index, route, write_atomic

SEEN_DAYS = 7


def _already_seen(cache: Path, session: str, names: list[str]) -> set[str]:
    """Names already suggested in this session; records the new ones. Never stops a hint from being shown."""
    if not session:
        return set()   # without a session id every request would share one file and hints would stop for good
    path = cache / f"seen-{hashlib.sha256(session.encode()).hexdigest()[:16]}.json"
    try:
        seen = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    before = set(seen)
    now = time.time()
    try:
        seen.update({n: now for n in names if n not in before})
        cache.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps(seen))
        for old in cache.glob("seen-*.json"):
            if now - old.stat().st_mtime > SEEN_DAYS * 86400:
                old.unlink(missing_ok=True)
    except OSError:
        pass
    return before


def claude_code(stdin_text: str, cache: Path | None = None) -> str:
    """Claude Code UserPromptSubmit hook: a short pointer to at most two skills, or nothing.

    Never raises: a router problem must not block the user's request. A skill is suggested at most once per
    session, because the pointer stays in context after the first time. Paths are absolute so the model's
    file tools can open them directly.
    """
    try:
        data = json.loads(stdin_text)
        prompt, session = data.get("prompt") or "", str(data.get("session_id") or "")
        if not prompt or "<task-notification>" in prompt[:200]:
            return ""
        cache = cache or cache_dir()
        cwd = data.get("cwd")   # the session's folder, which may differ from the hook process's
        packs = effective_packs(Path(cwd) if isinstance(cwd, str) and cwd else Path.cwd())
        hits = route(load_index(cache=cache, packs=packs), prompt)
        if not hits:
            return ""
        seen = _already_seen(cache, session, [h.name for h in hits])
        fresh = [h for h in hits if h.name not in seen]
        if not fresh:
            return ""
        lines = [f"[skills] {h.name}: {h.summary.rstrip('.')}. Read {h.path} if it applies." for h in fresh]
        return json.dumps(
            {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "\n".join(lines)}}
        )
    except Exception:
        return ""
