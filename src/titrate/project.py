"""A team's shared Titrate setup: titrate.toml at a project's root, applied with `titrate sync`.

A cloned repository is untrusted input. The file is only parsed, never run; unknown keys and ids are dropped; and
the router treats a file it cannot read as no file at all. The hook reads it on every prompt, so this module stays
cheap to import and to call.
"""

from __future__ import annotations

import functools
import os
import re
import stat
import time
import tomllib
from pathlib import Path

from . import owner
from .config import _toml_value, chosen_packs, settings_path, trusted_projects
from .router import write_atomic
from .skills import CURATED, content_root

PROJECT_FILE = "titrate.toml"
MAX_BYTES = 16 * 1024
MAX_DOTS = 100   # in one line: Python 3.11 to 3.13 take seconds for one key of thousands of parts
MAX_IDS = 64   # far more packs than exist; bounds the work a hostile file causes on every prompt
PACK_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
RULES = {"agents": "AGENTS.md", "cursor": ".cursor/rules/titrate.mdc", "gemini": "GEMINI.md",
         "copilot": ".github/copilot-instructions.md"}
OWNED = {"cursor"}   # Titrate owns the whole file; in the others it owns only its block
START, END = "<!-- titrate:start -->", "<!-- titrate:end -->"
BODY = ("## Skills\n\nThis project uses Titrate skills. When a task may match one, call the `find_skill` MCP tool, or"
        ' run `titrate route "<the task>"`, and read the skill it names before you start. Skip this for quick'
        " questions.\n")
MDC = "---\ndescription: Find a Titrate skill before starting a task that may match one\nalwaysApply: true\n---\n" + BODY
HEADER = "# Titrate project setup, shared by everyone who works here. Apply it with: titrate sync\n"


class ProjectError(Exception):
    """The project file or an instruction file cannot be changed safely."""


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


AT_ROOT = "it is at the root of a drive, file system or network share, where other users can create files"
PAST_MOUNT = "it is above a mount point, on another drive or file system"
ABOVE_HOME = "it is above your home folder"
TRUST_HINT = "; add the folder to trusted_projects in your settings to use it"
VERDICT_SECONDS = 2.0   # the hook walks twice per prompt (packs, then team notes); both share one check
_verdicts: dict[tuple, tuple[float, str | None]] = {}


@functools.lru_cache(maxsize=8)
def _home(text: str) -> Path:
    return Path(text).resolve()


def _dev(folder: Path) -> int:
    return os.stat(folder).st_dev   # on Windows the volume's serial number, so a volume mounted in a folder counts


def _trusted(folder: Path) -> bool:
    for t in trusted_projects()[0]:
        try:
            real = t.resolve()
        except (OSError, RuntimeError):
            real = t
        if folder.is_relative_to(t) or folder.is_relative_to(real):
            return True
    return False


def _check(start: Path, folder: Path, path: Path) -> str | None:
    """Why the project file in folder, at or above start, may not be used; None when it may."""
    dev = None
    for f in (start, *start.parents):   # one file system from start up to folder, which may itself be a mount point
        try:
            dev, prev = _dev(f), dev
        except FileNotFoundError:   # a start folder that does not exist yet
            continue
        if prev is not None and dev != prev:
            return PAST_MOUNT
        if f == folder:
            break
    why = owner.not_owned_why(path, folder)
    if why is None or _trusted(folder):
        return None
    return why + TRUST_HINT


def _verdict(start: Path, folder: Path, path: Path, st: os.stat_result) -> str | None:
    """_check, remembered for a moment: a replaced file is checked again at once. An edit in place, which can keep
    the same size and time stamp within one clock tick, keeps the owner the check is about."""
    key = (start, path, st.st_ino, st.st_mtime_ns, st.st_size)
    now = time.monotonic()
    hit = _verdicts.get(key)
    if hit and now < hit[0]:
        return hit[1]
    try:
        why = _check(start, folder, path)
    except OSError as exc:
        why = f"it cannot be checked ({exc.strerror or exc})"
    if len(_verdicts) > 64:
        _verdicts.clear()
    _verdicts[key] = (now + VERDICT_SECONDS, why)
    return why


def _walk(start: Path, report: bool) -> tuple[Path | None, list[tuple[Path, str]]]:
    """(the project file, the files passed over on the way to it, each with why). With report the walk goes on past
    where it stops, to name files someone may have planted there; without, it reads nothing above. One stat per
    folder; the slower checks run only for a file found."""
    try:
        start, home = start.resolve(), _home(str(Path.home()))
    except (OSError, RuntimeError):
        return None, []
    own, skipped, above = settings_path(), [], False
    for folder in (start, *start.parents):
        root = folder.parent == folder
        if (root or above) and not report:
            break
        path = folder / PROJECT_FILE
        try:
            st = os.stat(path)
        except (OSError, ValueError):
            st = None
        if st and stat.S_ISREG(st.st_mode) and not _same_file(path, own):
            why = AT_ROOT if root else ABOVE_HOME if above else _verdict(start, folder, path, st)
            if why is None:
                return path, skipped
            skipped.append((path, why))
            if why == PAST_MOUNT and not report:
                break   # every folder further up is past it too
        above = above or folder == home
    return None, skipped


def find_project(start: Path) -> Path | None:
    """The nearest titrate.toml at or above start that is not the user's own settings file. Anyone may create files
    in a shared folder above a project (C:\\, /tmp, a network mount), so, as for a .git folder, the walk stops at
    the home folder (whose own file applies), and never uses a file at a drive, file system or share root or past a
    mount point (one at the mount point itself applies). A file counts only when this user owns it and its folder,
    or it is in a folder the user's own settings list in trusted_projects."""
    return _walk(start, report=False)[0]


def skipped_projects(start: Path) -> list[tuple[Path, str]]:
    """The titrate.toml files find_project passes over from start, nearest first, each with why. For people only:
    it also looks above where find_project stops."""
    return _walk(start, report=True)[1]


def _ids(values: list, known) -> tuple[list[str], list[str]]:
    """(known ids in file order without repeats, everything else as text)."""
    unique = list(dict.fromkeys(v for v in values if isinstance(v, str)))[:MAX_IDS]
    keep = [v for v in unique if v in known]
    kept = set(keep)
    return keep, list(dict.fromkeys(str(v) for v in values if not (isinstance(v, str) and v in kept)))


def _notes_rel(value) -> str | None:
    """memory.notes as a plain relative folder ("docs/notes"), or None for anything that could name a place outside
    the project: an absolute or drive path, `..`, a colon (drives, NTFS streams), a control character."""
    if not isinstance(value, str) or len(value) > 255 or not value.isprintable() or ":" in value:
        return None
    text = value.replace("\\", "/")
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if text.startswith("/") or not parts or ".." in parts:
        return None
    return "/".join(parts)


def _memory(data: dict) -> tuple[str | None, list[str]]:
    table = data.get("memory")
    if table is None:
        return None, []
    if not isinstance(table, dict):
        return None, ["memory (not a table)"]
    dropped = [f"memory.{k}" for k in list(table)[:MAX_IDS] if k != "notes"]
    rel = _notes_rel(table.get("notes"))
    if "notes" in table and rel is None:
        dropped.append("memory.notes (not a relative folder inside the project)")
    return rel, dropped


def clean(data: dict, root: Path | None = None) -> tuple[dict, list[str]]:
    """(known packs, rules and team notes folder, what was dropped). Empty packs count as no packs, so the user's
    choice applies."""
    settings, dropped = {}, []
    packs = data.get("packs")
    if isinstance(packs, list):
        folder = (root or content_root()) / "skills"
        known = {n for n in os.listdir(folder) if PACK_ID.fullmatch(n)} | {CURATED}
        keep, extra = _ids(packs, known)
        dropped += extra
        if keep:
            settings["packs"] = keep
    elif "packs" in data:
        dropped.append("packs (not a list)")
    rules = data.get("rules")
    if isinstance(rules, list):
        keep, extra = _ids(rules, RULES)
        settings["rules"] = [r for r in RULES if r in keep]
        dropped += extra
    elif "rules" in data:
        dropped.append("rules (not a list)")
    notes, extra = _memory(data)
    dropped += extra
    if notes:
        settings["notes"] = notes
    guard = data.get("guard")
    if isinstance(guard, dict):
        settings["guard"] = guard   # checked rule by rule where it is used, so one bad rule drops only itself
    elif "guard" in data:
        dropped.append("guard (not a table)")
    return settings, dropped


def _load(text: str) -> dict:
    if any(line.count(".") > MAX_DOTS for line in text.splitlines()):
        raise ValueError("a line has too many dots")
    return tomllib.loads(text)


def parse_project(text: str, root: Path | None = None) -> tuple[dict, list[str]]:
    """(known packs and rules, what was dropped). Raises ProjectError when the text is not valid TOML."""
    try:
        return clean(_load(text), root)
    except (ValueError, RecursionError) as exc:
        raise ProjectError(f"{PROJECT_FILE} could not be read ({exc}); fix it, then try again") from exc


def read_project(path: Path, root: Path | None = None) -> dict:
    """The project's known packs and rules; {} when the file cannot be read. Never raises."""
    try:
        if path.stat().st_size > MAX_BYTES:
            return {}
        return parse_project(path.read_text(encoding="utf-8"), root)[0]
    except (OSError, ValueError, ProjectError):
        return {}


def notes_setting(path: Path) -> str | None:
    """The project's team notes folder as written (relative), without checking packs; None when the file names none
    or is not valid TOML. Raises OSError when it cannot be read, which may pass (a checkout, a scanner, a share)."""
    if path.stat().st_size > MAX_BYTES:
        return None
    try:
        return _memory(_load(path.read_bytes().decode("utf-8")))[0]
    except (ValueError, RecursionError):   # UnicodeDecodeError is a ValueError
        return None


def read_notes(path: Path) -> str | None:
    """notes_setting, None when the file cannot be read. Never raises; touches no folder, so it is safe on the hook's
    path."""
    try:
        return notes_setting(path)
    except OSError:
        return None


def _is_link(st: os.stat_result) -> bool:
    # a Windows junction or symlink is a name surrogate; OneDrive's placeholders are reparse points too, but not that
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_reparse_tag", 0) & 0x20000000)


def notes_folder(root: Path, rel: str) -> Path:
    """root/rel, the team notes folder, when no part of it is a link or a file; parts may be missing yet, since a team
    writes its first note there. Raises ProjectError otherwise. Never follows a link, so a cloned repository cannot
    point Titrate anywhere else, nor make it wait on a network path."""
    path = root
    for part in rel.split("/"):
        path = path / part
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            break
        except OSError as exc:
            raise ProjectError(f"memory.notes {rel!r} cannot be read ({exc.strerror or exc})") from exc
        if _is_link(st):
            raise ProjectError(f"memory.notes {rel!r} goes through a link, so Titrate will not read it")
        if not stat.S_ISDIR(st.st_mode):
            raise ProjectError(f"memory.notes {rel!r} is not a folder")
    return root / rel


def effective_packs(start: Path, root: Path | None = None) -> list[str] | None:
    """The packs the router suggests from: the project's, else the user's, else None for every skill."""
    path = find_project(start)
    return (read_project(path, root).get("packs") if path else None) or chosen_packs()


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _depth(line: str) -> int:
    """How many more [ than ] the line opens, outside strings and comments."""
    return _scan(line)[0]


def _scan(line: str) -> tuple[int, str]:
    """(how many more [ than ] the line opens outside strings, its comment)"""
    depth, quote, escaped = 0, "", False
    for i, ch in enumerate(line):
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\" and quote == '"':
                escaped = True
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return depth, line[i:].rstrip()
        elif ch in "[]":
            depth += 1 if ch == "[" else -1
    return depth, ""


def _ending(line: str) -> str:
    return line[len(line.rstrip("\r\n")):]


def _set_key(lines: list[str], key: str, value: list[str] | None, nl: str) -> list[str]:
    """Replace, add or (value None) drop a top-level `key = [...]` in lines that keep their own line endings."""
    out, i, table, carry, done = [], 0, None, 0, False
    pattern = re.compile(rf"[ \t]*{key}[ \t]*=")
    new = None if value is None else f"{key} = {_toml_value(value)}"
    while i < len(lines):
        line = lines[i]
        i += 1
        if table is None and carry <= 0:
            if line.lstrip().startswith("["):
                table = len(out)
            elif pattern.match(line):
                end, depth = i - 1, _depth(line)
                while depth > 0 and end + 1 < len(lines):   # an array written over several lines
                    end += 1
                    depth += _depth(lines[end])
                notes = [note for one in lines[i - 1:end + 1] if (note := _scan(one)[1])]
                if new is not None and not done:
                    if end == i - 1:   # a comment stays where it was, or above a list that was on several lines
                        out.append("  ".join([new, *notes]) + _ending(lines[end]))
                    else:
                        out += [note + nl for note in notes] + [new + _ending(lines[end])]
                done, i = True, end + 1
                continue
        if table is None:
            carry = carry + _depth(line) if carry > 0 else _depth(line)
        out.append(line)
    if new is not None and not done:
        at = len(out) if table is None else table
        while at > 0 and not out[at - 1].strip():
            at -= 1
        if at and not _ending(out[at - 1]):
            out[at - 1] += nl
        out.insert(at, new + nl)
    return out


def edit_project(text: str | None, changes: dict[str, list[str] | None]) -> str:
    """titrate.toml with each key in changes set (a list) or removed (None), every other value unchanged.

    Raises ProjectError when the file is not valid TOML or the edit would change anything else.
    """
    try:
        before = {} if text is None else tomllib.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ProjectError(f"{PROJECT_FILE} is not valid TOML ({exc}); fix it, then try again") from exc
    text = HEADER if text is None else text
    lines = text.splitlines(keepends=True)
    for key, value in changes.items():
        lines = _set_key(lines, key, value, _newline(text))
    new = "".join(lines)
    expected = {k: v for k, v in before.items() if k not in changes}
    expected |= {k: v for k, v in changes.items() if v is not None}
    try:
        ok = tomllib.loads(new) == expected
    except (ValueError, RecursionError):
        ok = False
    if not ok:
        raise ProjectError(f"could not update {PROJECT_FILE} safely; edit its packs and rules lines by hand")
    return new


def check_project_path(root: Path, path: Path) -> None:
    """Raises ProjectError when writing path would change a file outside root or the user's own settings."""
    if not path.resolve().is_relative_to(root.resolve()) or _same_file(path, settings_path()):
        raise ProjectError(f"{path} leads outside the project or to your own settings, so Titrate will not write it")


def _find_block(text: str) -> tuple[int, int] | None:
    start = text.find(START)
    if start < 0:
        return None
    end = text.find(END, start)
    if end < 0:
        raise ProjectError(f"has {START} without {END}; fix it by hand")
    return start, end + len(END)


def _without_block(text: str, start: int, end: int) -> str:
    """Undo the append: the block, its line break, and the blank line (two breaks without a final newline)."""
    nl = _newline(text)
    before, after = text[:start], text[end:]
    trailing = after.startswith(nl)
    after = after[len(nl):] if trailing else after
    for _ in range(1 if trailing or after else 2):
        before = before.removesuffix(nl)
    return before + after


def _shared(old: str | None, want: bool) -> tuple[str, str | None] | None:
    if old is None:
        return ("added", f"{START}\n{BODY}{END}\n") if want else None
    nl = _newline(old)
    block = f"{START}\n{BODY}{END}".replace("\n", nl)
    span = _find_block(old)
    if span is None:
        if not want:
            return None
        if not old:
            return "added", nl + block + nl   # the blank line marks a file that existed, so removal keeps it
        if old.endswith(nl):
            return "added", old + nl + block + nl
        # A file without a final newline gets none after the block either, so removal can restore it exactly.
        return "added", old + nl + nl + block
    start, end = span
    if not want:
        rest = _without_block(old, start, end)
        return "removed", None if start == 0 and not rest else rest   # only a file Titrate created is deleted
    if old[start:end].replace("\r\n", "\n") == block.replace("\r\n", "\n"):
        return "unchanged", old
    return "updated", old[:start] + block + old[end:]


def _owned(old: str | None, want: bool) -> tuple[str, str | None] | None:
    if old is None:
        return ("added", MDC) if want else None
    if not want:
        if old.replace("\r\n", "\n") != MDC:
            return "kept", old   # someone else's file of the same name, or edited since: theirs now
        return "removed", None
    return ("unchanged", old) if old.replace("\r\n", "\n") == MDC else ("updated", MDC)


def plan_rules(root: Path, rules: list[str]) -> list[dict]:
    """What syncing would do to each instruction file that is wanted or holds Titrate's text. Changes nothing.

    Each entry: file (relative, for people), path, status (added, updated, removed, unchanged, kept or skipped), and
    text, the new content; None deletes the file. Rules whose files are links to one file are planned together.
    """
    base = root.resolve()
    order: list = []
    groups: dict[Path, list[str]] = {}
    for rule, rel in RULES.items():
        try:
            real = (root / rel).resolve()
            problem = "" if real.is_relative_to(base) else "leads outside the project, so Titrate will not write it"
        except (OSError, RuntimeError) as exc:
            real, problem = None, str(exc)
        if problem:
            if rule in rules:
                order.append({"file": rel, "path": root / rel, "status": "skipped", "text": None, "reason": problem})
            continue
        if real not in groups:
            order.append(real)
        groups.setdefault(real, []).append(rule)
    out = []
    for item in order:
        if isinstance(item, dict):
            out.append(item)
            continue
        members = groups[item]
        want = any(r in rules for r in members)
        rule = next((r for r in members if not (root / RULES[r]).is_symlink()), members[0])
        rel = RULES[rule]
        path = root / rel
        try:
            old = path.read_bytes().decode("utf-8") if path.is_file() else None
            step = (_owned if rule in OWNED else _shared)(old, want)
        except (OSError, UnicodeDecodeError, ProjectError) as exc:
            if want or path.exists():
                out.append({"file": rel, "path": path, "status": "skipped", "text": None, "reason": str(exc)})
            continue
        if step:
            entry = {"file": rel, "path": path, "status": step[0], "text": step[1]}
            if step[0] == "kept":
                entry["reason"] = "not Titrate's text, so it stays"
            out.append(entry)
    return out


def apply_rules(root: Path, plan: list[dict]) -> None:
    """Carry out a plan in order. Raises ProjectError naming the file that could not be written."""
    for step in plan:
        if step["status"] not in ("added", "updated", "removed"):
            continue
        path = step["path"]
        try:
            if step["text"] is None:
                path.unlink(missing_ok=True)
                for folder in path.relative_to(root).parents:   # folders Titrate made for the file, if now empty
                    if folder == Path("."):
                        break
                    try:
                        (root / folder).rmdir()
                    except OSError:
                        break
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                write_atomic(path, step["text"], newline="")
        except OSError as exc:
            raise ProjectError(f"{step['file']} could not be written ({exc})") from exc
