"""The short way for the hook that runs on every message, and what it shows.

Loading Python modules takes most of a hook's time, so this file loads only match.py. It answers from two files that the
full way in hooks.py leaves in the cache folder: the index, and a note saying what your settings meant. When something else
could count (a project file, memory with recall, changed settings or skills), answer() gives None and the full way runs.
"""

import json
import os
import sys
import time

from .match import Hit, fingerprint, sha256, suggest

NOTE = "hook.json"
POSSIBLE_SEEN = "possible:"   # seen-cache prefix: a skill named as possible may still get a full hint later
SEEN_DAYS = 7
AUTOMATIC = ("<task-notification", "<agent-message", "<cross-session-message", "<system-reminder", "[SYSTEM NOTIFICATION",
             "Another Claude session sent a message")


def places() -> tuple[str, str]:
    """(settings folder, cache folder): config_dir() and cache_dir() as text."""
    home = os.path.expanduser("~")
    if os.name == "nt":
        return (os.path.join(os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming"), "titrate"),
                os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local"), "titrate", "Cache"))
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Application Support", "titrate"), os.path.join(home, "Library", "Caches", "titrate")
    return (os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "titrate"),
            os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(home, ".cache"), "titrate"))


def settings_mark(settings: str) -> str:
    """Changes with the user's settings file. Only this is kept: the file may hold keys."""
    try:
        with open(os.path.join(settings, "titrate.toml"), "rb") as f:
            return sha256(f.read()).hexdigest()
    except FileNotFoundError:
        return ""


def automatic(prompt: str) -> bool:
    """Whether a program wrote this message: a finished task, or another agent's report. Claude Code sends those through
    the same hook, and a hint on them only costs tokens. A person who asks about such a message starts with own words."""
    return prompt.lstrip().startswith(AUTOMATIC)


def answer(stdin_text: str) -> str | None:
    """What the hook prints for a message, or None when only the full way can tell."""
    data = json.loads(stdin_text)
    prompt, session = data.get("prompt") or "", str(data.get("session_id") or "")
    if not prompt or automatic(prompt):
        return ""
    settings, cache = places()
    note = _load(os.path.join(cache, NOTE))
    if note.get("by") != __file__ or note.get("settings") != settings_mark(settings):
        return None
    cwd = data.get("cwd")   # the session's folder, which may differ from the hook process's
    if _in_project(cwd if isinstance(cwd, str) and cwd else os.getcwd()):
        return None
    content = fingerprint(note["root"], os.path.join(settings, "mine"))
    hits, sure = suggest(_load(os.path.join(cache, f"router-{content}{note['packs']}.json")), prompt)
    return show(cache, session, hits, sure) if hits else ""


def _load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _in_project(folder: str) -> bool:
    """Whether a project file lies at or above folder. It may not count, which the full way decides."""
    folder, above = os.path.realpath(folder), ""
    while folder != above:
        if os.path.lexists(os.path.join(folder, "titrate.toml")):
            return True
        folder, above = os.path.dirname(folder), folder
    return False


def hint_line(hit: Hit) -> str:
    return f"[skills] {hit.name}: {hit.summary.rstrip('.')}. Read {hit.path} if it applies."


def possible_line(hits: list[Hit]) -> str:
    """One line for skills that may not fit. Their names say what they are for, so only the folders are given, with the
    part they share written once."""
    folders = [os.path.dirname(h.path) for h in hits]
    start = "[skills] Possible skills, only if one fits this request; then read its SKILL.md first"
    try:
        base = os.path.commonpath([os.path.dirname(f) for f in folders])
        return f"{start}. In {base}: {', '.join(os.path.relpath(f, base) for f in folders)}"
    except ValueError:   # on two drives
        return f"{start}: {', '.join(folders)}"


def show(cache: str, session: str, hits: list[Hit], sure: bool, notes: dict[str, str] | None = None, notice: str = "",
         most_notes: int = 0) -> str:
    """The hook's answer, without what this session was shown before. notes: the line for each, by its key."""
    notes = notes or {}

    def choose(seen: set[str]) -> list[str]:
        new = [h.name for h in hits if h.name not in seen]
        skills = new if sure else [POSSIBLE_SEEN + n for n in new if POSSIBLE_SEEN + n not in seen]
        return skills + [k for k in notes if k not in seen][:most_notes]

    fresh = set(_remember(cache, session, choose))
    lines = [hint_line(h) for h in hits if h.name in fresh]
    possible = [h for h in hits if POSSIBLE_SEEN + h.name in fresh]
    lines += [possible_line(possible)] if possible else []
    pointers = [line for key, line in notes.items() if key in fresh]
    lines += [notice, *pointers] if pointers else []
    if not lines:
        return ""
    return json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "\n".join(lines)}})


def _remember(cache: str, session: str, choose) -> list[str]:
    """choose(names already shown in this session), recorded as shown. Never stops a hint from being shown."""
    if not session:
        return choose(set())   # without a session id every request would share one file and hints would stop for good
    path = os.path.join(cache, f"seen-{sha256(session.encode()).hexdigest()[:16]}.json")
    try:
        seen = dict(_load(path))
    except (OSError, ValueError, TypeError):
        seen = {}
    chosen = choose(set(seen))
    if chosen:
        try:
            write_private(path, json.dumps(seen | dict.fromkeys(chosen, time.time())))   # it may name notes
        except OSError:
            pass
        _forget_old(cache)
    return chosen


def _forget_old(cache: str) -> None:
    try:
        names = [n for n in os.listdir(cache) if n.startswith("seen-")]
    except OSError:
        return
    for name in names:
        old = os.path.join(cache, name)
        try:
            if time.time() - os.stat(old).st_mtime > SEEN_DAYS * 86400:
                os.unlink(old)
        except OSError:   # another session's hook was faster, or has it open
            continue


def write_private(path: str, text: str) -> None:
    """Whole or not at all, and readable by this user only."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            f.write(text)
        for wait in (0.01, 0.02, 0.05, 0.1, None):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:   # Windows, while another program reads the file, which takes a moment
                if os.name != "nt" or wait is None:
                    raise
                time.sleep(wait)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def use_utf8() -> None:
    # Windows consoles default to a legacy code page; AI tools send and expect UTF-8.
    for stream, errors in ((sys.stdin, "strict"), (sys.stdout, "replace"), (sys.stderr, "replace")):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors=errors)


def run() -> int:
    """`titrate hook claude-code`: the message on stdin, the answer on stdout. Always 0."""
    try:
        use_utf8()
        text = sys.stdin.read()
        try:
            out = answer(text)
        except Exception:   # nothing prepared yet, or not readable
            out = None
        if out is None:
            from .hooks import claude_code

            out = claude_code(text)
        if out:
            print(out)
    except Exception:
        pass   # a hook must never block the user's request
    return 0
