"""Coordination between AI sessions in one project: who is here, which files they hold, and the notes they leave.

Everything lives in one private JSON file next to the settings, guarded by a file lock, so no server is needed. Windows
and WSL keep separate settings folders, so sessions on both sides share state only through one shared server.
Claims are advisory: they warn other sessions and never block a write.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from . import locks, router
from .config import config_dir, load_settings

SESSION_TTL = 15 * 60
HOOKED_TTL = 2 * 60 * 60   # a hook says when these end, so a quiet one is most likely still open
CLAIM_MINUTES = 30
MAX_CLAIM_MINUTES = 8 * 60
MAX_TEXT = 4000
MAX_PATH = 500
MAX_MESSAGES = 500
MESSAGE_DAYS = 7
LOCK_WAIT = 5.0
SESSION_TEXT = ("id", "name", "tool", "project", "root", "key_hash")
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")


class CoordError(Exception):
    pass


def enabled(settings: dict | None = None) -> bool:
    """Whether the MCP tools and the Claude Code hooks take part. The titrate coord command always works."""
    table = (load_settings() if settings is None else settings).get("coord")
    return isinstance(table, dict) and table.get("enabled") is True


def state_dir() -> Path:
    return config_dir() / "coord"


def _empty() -> dict:
    return {"version": 1, "sessions": {}, "claims": [], "messages": []}


def _valid_shape(data) -> bool:
    if not isinstance(data, dict) or data.get("version") != 1:
        return False
    sessions, claims, messages = data.get("sessions"), data.get("claims"), data.get("messages")
    return (isinstance(sessions, dict) and isinstance(claims, list) and isinstance(messages, list)
            and all(isinstance(x, dict) for x in (*sessions.values(), *claims, *messages)))


def _load(path: Path, write: bool) -> dict:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return _empty()
    except OSError as exc:   # never treated as empty: the next write would erase every session
        raise CoordError(f"could not read the coord state: {exc.strerror or exc}") from exc
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if _valid_shape(data):
        return data
    if write:
        with contextlib.suppress(OSError):
            path.replace(path.with_name("state.json.bad"))
    return _empty()


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _prune(data: dict) -> None:
    now = time.time()
    claims = [c for c in data["claims"]
              if _number(c.get("until")) and c["until"] > now and isinstance(c.get("path"), str)]
    # A live claim keeps its session too, so a long claim lasts as long as it was asked for.
    holding = {c.get("session") for c in claims}
    data["sessions"] = {
        sid: s for sid, s in data["sessions"].items()
        if s.get("id") == sid and all(isinstance(s.get(k), str) for k in SESSION_TEXT)
        and _number(s.get("started")) and _number(s.get("seen"))
        and (now - s["seen"] <= (HOOKED_TTL if s.get("hooked") is True else SESSION_TTL) or sid in holding)
    }
    data["claims"] = [c for c in claims if c.get("session") in data["sessions"]]
    cutoff = now - MESSAGE_DAYS * 24 * 60 * 60
    data["messages"] = [m for m in data["messages"] if _number(m.get("at")) and m["at"] >= cutoff][-MAX_MESSAGES:]


@contextlib.contextmanager
def _transaction(write: bool = True, wait: float | None = None):
    folder = state_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    deadline = time.monotonic() + (LOCK_WAIT if wait is None else wait)
    while True:
        with locks.file_lock(folder / "state.lock") as held:
            if held:
                data = _load(folder / "state.json", write)
                _prune(data)
                yield data
                if write:
                    router.write_atomic(folder / "state.json", json.dumps(data, indent=1), private=True)
                return
        if time.monotonic() >= deadline:
            raise CoordError("coord is busy; try again in a moment")
        time.sleep(0.05)


def _local(path: Path) -> Path:
    """One `titrate mcp --http` server can serve Windows and WSL, so a drive may arrive in the other side's spelling."""
    if os.name == "nt":
        drive = re.fullmatch(r"/mnt/([A-Za-z])(/.*)?", path.as_posix())
        return Path(f"{drive[1]}:{drive[2] or '/'}") if drive else path
    drive = re.fullmatch(r"([A-Za-z]):[\\/](.*)", str(path))
    mount = Path("/mnt", drive[1].lower()) if drive else None
    return mount / drive[2].replace("\\", "/") if mount and mount.is_dir() else path


def project_root(start: Path) -> Path:
    resolved = _local(start).resolve()
    for folder in (resolved, *resolved.parents):
        if (folder / ".git").exists():
            return folder
    return resolved


def _drive_key(text: str) -> str:
    if re.fullmatch(r"[A-Za-z]:/*", text):
        return text[0].lower() + ":/"
    return text.rstrip("/").lower()


def project_key(folder: Path) -> str:
    text = folder.resolve().as_posix()
    mnt = re.fullmatch(r"/mnt/([A-Za-z])(?:/(.*))?", text)
    if mnt:
        rest = mnt.group(2) or ""
        return _drive_key(f"{mnt.group(1)}:/{rest}")
    drive = re.fullmatch(r"([A-Za-z]):(?:/(.*))?", text)
    if drive:
        rest = drive.group(2) or ""
        return _drive_key(f"{drive.group(1)}:/{rest}")
    if text != "/":
        text = text.rstrip("/")
    return text


def _is_drive_key(key: str) -> bool:
    return bool(re.match(r"[A-Za-z]:/", key))


def _relative(root: Path, key: str, path: str) -> str:
    if os.name != "nt" and _is_drive_key(key):   # a Windows client of a server in WSL
        path = path.replace("\\", "/")
    candidate = _local(Path(path))
    if not candidate.is_absolute():
        candidate = root / candidate
    candidate = candidate.resolve()
    base = root.resolve()
    if candidate == base or not candidate.is_relative_to(base):
        raise CoordError(f"{path} is outside the project {base}; use a path inside it")
    rel = candidate.relative_to(base).as_posix()
    if not rel.isprintable():
        raise CoordError("a path cannot hold control characters")
    if len(rel) > MAX_PATH:
        raise CoordError(f"a path can have up to {MAX_PATH} characters")
    return rel.lower() if _is_drive_key(key) else rel


def _overlaps(a: str, b: str) -> bool:
    return a == b or b.startswith(a + "/") or a.startswith(b + "/")


def _clean(text: str) -> str:
    """Text from one session is shown in another's terminal, so escape sequences are taken out."""
    return "".join(c for c in text or "" if c.isprintable() or c in "\n\t").strip()


def _conflicts(data: dict, project: str, rel: str, own: str | None) -> list[dict]:
    found = []
    for c in data["claims"]:
        holder = data["sessions"][c["session"]]
        if holder["id"] != own and holder["project"] == project and _overlaps(rel, c["path"]):
            found.append({"path": rel, "held_by": holder["name"], "reason": c.get("reason", ""), "until": c["until"]})
    return found


def _session(data: dict, key: str) -> dict:
    """The session holding this key. Any call that writes also counts as a sign of life."""
    if not isinstance(key, str):
        key = ""
    digest = _hash(key)
    for session in data["sessions"].values():
        stored = session.get("key_hash")
        if isinstance(stored, str) and secrets.compare_digest(stored, digest):
            session["seen"] = time.time()
            return session
    raise CoordError("this session is not known or has expired; join again")


def _public(session: dict) -> dict:
    return {k: session[k] for k in ("id", "name", "tool", "project", "root", "started", "seen")}


def _check_name(name: str, what: str) -> None:
    if not NAME.fullmatch(name):
        raise CoordError(f"{what} {name!r} must be lowercase letters, digits and dashes, up to 32 characters")


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _add(data: dict, start: Path, name: str, tool: str, key: str) -> dict:
    """A new session record. Its id comes from the key, so messages still reach a session that joins again with it."""
    root, now = project_root(start), time.time()
    session = {"id": _hash(key)[:8], "name": name, "tool": tool, "project": project_key(root), "root": str(root),
               "started": now, "seen": now, "key_hash": _hash(key)}
    data["sessions"][session["id"]] = session
    return session


def join(start: Path, name: str | None = None, tool: str = "cli") -> dict:
    folder = _local(start)
    if not (folder.is_absolute() or folder.as_posix().startswith("/")):   # on Windows, /home/... is a folder in WSL
        raise CoordError(f"{start} is not an absolute folder on this machine")
    with _transaction() as data:
        project = project_key(project_root(start))
        _check_name(tool, "tool")
        live = [s for s in data["sessions"].values() if s.get("project") == project]
        taken = {s.get("name") for s in live}
        if name is not None:
            _check_name(name, "name")
            if name == "all":
                raise CoordError("the name all means every session; choose another name")
            if name in taken:
                raise CoordError(f"the name {name} is already used in this project; choose another name")
        else:
            n = 1
            while f"{tool}-{n}" in taken:
                n += 1
            name = f"{tool}-{n}"
        while True:
            key = secrets.token_hex(24)   # hex, so a key never starts with - and reads as an option
            if _hash(key)[:8] not in data["sessions"]:
                break
        session = _add(data, start, name, tool, key)
        return {"id": session["id"], "name": name, "key": key, "project": project}


def heartbeat(key: str) -> dict:
    with _transaction() as data:
        return _public(_session(data, key))


def _remove(data: dict, sid: str) -> None:
    data["sessions"].pop(sid, None)
    data["claims"] = [c for c in data["claims"] if c["session"] != sid]


def leave(key: str) -> None:
    with _transaction() as data:
        _remove(data, _session(data, key)["id"])


def claim(key: str, paths: list[str], minutes: int = CLAIM_MINUTES, reason: str = "") -> dict:
    with _transaction() as data:
        session = _session(data, key)
        root, project, sid = Path(session["root"]), session["project"], session["id"]
        try:
            minutes = int(minutes)
        except (TypeError, ValueError):
            minutes = CLAIM_MINUTES
        minutes = max(1, min(minutes, MAX_CLAIM_MINUTES))
        clean_reason = " ".join(_clean(reason).split())[:200]
        until = time.time() + minutes * 60
        claimed, conflicts = [], []
        for path in paths:
            rel = _relative(root, project, path)
            held = _conflicts(data, project, rel, sid)
            if held:
                conflicts += held
                continue
            renew = [c for c in data["claims"] if c.get("session") == sid and c.get("path") == rel]
            if renew:
                for c in renew:
                    c["until"], c["reason"] = until, clean_reason
            else:
                data["claims"].append({"session": sid, "path": rel, "until": until, "reason": clean_reason})
            claimed.append(rel)
        return {"claimed": claimed, "conflicts": conflicts}


def _release(data: dict, session: dict, paths: list[str] | None) -> list[str]:
    sid = session["id"]
    claims = data["claims"]
    if paths is None:
        released = [c["path"] for c in claims if c.get("session") == sid]
        data["claims"] = [c for c in claims if c.get("session") != sid]
        return released
    root, project = Path(session["root"]), session["project"]
    wanted = {_relative(root, project, p) for p in paths}
    released, kept = [], []
    for c in claims:
        if c.get("session") == sid and c.get("path") in wanted:
            if c["path"] not in released:
                released.append(c["path"])
        else:
            kept.append(c)
    data["claims"] = kept
    return released


def release(key: str, paths: list[str] | None = None) -> list[str]:
    with _transaction() as data:
        session = _session(data, key)
        return _release(data, session, paths)


def check(start: Path, paths: list[str], key: str | None = None) -> list[dict]:
    with _transaction(write=False) as data:
        root = project_root(start)
        project = project_key(root)
        exclude = _session(data, key)["id"] if key is not None else None
        conflicts = []
        for path in paths:
            rel = _relative(root, project, path)
            conflicts += _conflicts(data, project, rel, exclude)
        return conflicts


def _send(data: dict, session: dict, to: str, text: str, kind: str) -> dict:
    project, target = session["project"], None
    if to != "all":
        if to == session["name"]:
            raise CoordError("you cannot send a message to yourself; address another session or \"all\"")
        target = next((s for s in data["sessions"].values()
                       if s.get("project") == project and s.get("name") == to), None)
        if target is None:
            raise CoordError(f"no session named {to!r} in this project; use a name from status or \"all\"")
    text = _clean(text)
    if not text:
        raise CoordError("the message text is empty; write something to send")
    if len(text) > MAX_TEXT:
        raise CoordError(f"the message is longer than {MAX_TEXT} characters; shorten it")
    record = {
        "id": secrets.token_hex(4),
        "project": project,
        "from": session["name"],
        "from_id": session["id"],
        "to": to,
        "to_id": target["id"] if target else None,
        "kind": kind,
        "text": text,
        "at": time.time(),
        "read_by": [],
    }
    data["messages"].append(record)
    return {**record, "read_by": list(record["read_by"])}


def send(key: str, to: str, text: str, kind: str = "note") -> dict:
    with _transaction() as data:
        session = _session(data, key)
        return _send(data, session, to, text, kind)


def inbox(key: str, unread_only: bool = True, mark_read: bool = True) -> list[dict]:
    with _transaction(write=mark_read) as data:
        session = _session(data, key)
        sid, project = session["id"], session["project"]
        messages = [m for m in data["messages"]
                    if m.get("project") == project and m.get("from_id") != sid
                    and (m.get("to") == "all" or m.get("to_id") == sid)]
        if unread_only:
            messages = [m for m in messages if sid not in m.get("read_by", [])]
        messages.sort(key=lambda m: m.get("at", 0))
        if mark_read:
            for m in messages:
                if sid not in m.setdefault("read_by", []):
                    m["read_by"].append(sid)
        return [{**m, "read_by": list(m.get("read_by", []))} for m in messages]


def handoff(key: str, note: str) -> dict:
    with _transaction() as data:
        session = _session(data, key)
        message = _send(data, session, "all", note, "handoff")
        _release(data, session, None)
        return message


def status(start: Path) -> dict:
    with _transaction(write=False) as data:
        root = project_root(start)
        project = project_key(root)
        sessions = []
        for s in data["sessions"].values():
            if s.get("project") != project:
                continue
            claims = [{"path": c["path"], "until": c["until"], "reason": c.get("reason", "")}
                      for c in data["claims"] if c.get("session") == s["id"]]
            sessions.append({
                "id": s["id"],
                "name": s["name"],
                "tool": s["tool"],
                "started": s["started"],
                "seen": s["seen"],
                "claims": claims,
            })
        sessions.sort(key=lambda s: s["name"])
        return {"project": project, "sessions": sessions}
