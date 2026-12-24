"""Team notes: Markdown files a team keeps in its repository, named by `[memory] notes` in the project titrate.toml.

Each clone is its own namespace, `team:<hash of the project folder>`: short, with no local path, and never mixed
with another clone's notes (or another branch's versions of them). Committed notes never hold an id: a team write
turns the ids it supersedes into file names, which carry across clones. Which folder backs which namespace is kept in
team-folders.json in the memory folder, so any refresh can check each declaration again. The repository is untrusted:
the hook only reads the project file, nothing here follows a link, and a note is read only from the plain file the
walk found.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import NamedTuple

from ..config import settings_path
from ..project import (
    PROJECT_FILE,
    ProjectError,
    _is_link,
    _same_file,
    find_project,
    notes_folder,
    notes_setting,
    read_notes,
)
from ..router import write_atomic
from .settings import safe_name

PREFIX = "team:"
REGISTRY = "team-folders.json"
MAX_NOTES = 1000
MAX_NOTE_BYTES = 256 * 1024
MAX_ENTRIES = 10_000   # files and folders looked at in one walk, so a huge folder never slows a refresh
MAX_FOLDERS = 256
ID = re.compile(r"([^:/]+):([A-Za-z0-9_-]*)-[0-9a-f]{10}/(.+)")   # any note id, as knowledge-mcp writes them


class Team(NamedTuple):
    namespace: str
    root: Path
    rel: str
    folder: Path


class Unsafe(OSError):
    """A team file left out on purpose: a link, not a regular file, too large, or not the file the walk found."""


def is_team(namespace: str) -> bool:
    return namespace.startswith(PREFIX)


def namespace_for(root: Path) -> str:
    """team:<hash of the resolved project folder>."""
    return PREFIX + hashlib.sha256(str(root).encode("utf-8", "surrogateescape")).hexdigest()[:12]


def source_key(rel: str) -> str:
    """settings.source_key for a team folder: from the folder as the project names it, not where the clone is."""
    prefix = re.sub(r"[^A-Za-z0-9_-]+", "", rel.rsplit("/", 1)[-1])[:24]
    return f"{prefix}-{hashlib.sha256(rel.encode()).hexdigest()[:10]}"


def id_prefix(t: Team) -> str:
    return f"{safe_name(t.namespace)}:{source_key(t.rel)}/"


def find(directory: str | Path, check: bool = True) -> Team | None:
    """The team notes the project around directory declares, or None. check=False only reads the project file (for the hook); check=True also refuses a folder reached through a link,
    raising ProjectError."""
    directory = Path(directory)
    path = find_project(directory)
    rel = read_notes(path) if path else None
    if rel is None:
        return None
    root = path.parent
    return Team(namespace_for(root), root, rel, notes_folder(root, rel) if check else root / rel)


def from_root(root: Path, namespace: str | None = None) -> Team | None:
    """The team a registered project folder declares now; None when it declares none any more (no project file, no
    key, not a folder), so its rows go. Raises OSError while that cannot be told (a project file that cannot be read,
    a share offline), so its rows stay."""
    path = root / PROJECT_FILE
    try:
        if _same_file(path, settings_path()):
            return None
        rel = notes_setting(path)
    except FileNotFoundError:
        return None   # the clone or its project file is gone
    if rel is None:
        return None
    try:
        folder = notes_folder(root, rel)
    except ProjectError as exc:
        if isinstance(exc.__cause__, OSError):
            raise exc.__cause__ from None
        return None
    return Team(namespace or namespace_for(root), root, rel, folder)


def load_registry(data_dir: Path) -> dict[Path, str]:
    """Registered project folders and the namespace each had; {} for a missing or odd file."""
    try:
        path = data_dir / REGISTRY
        if path.stat().st_size > 256 * 1024:
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {Path(k): v for k, v in list(raw.items())[:MAX_FOLDERS]
            if isinstance(v, str) and is_team(v) and Path(k).is_absolute()}


def save_registry(data_dir: Path, folders: dict[Path, str]) -> None:
    kept = dict(sorted((str(k), v) for k, v in folders.items())[:MAX_FOLDERS])
    write_atomic(data_dir / REGISTRY, json.dumps(kept, indent=1) + "\n", private=True)


def own_supersedes(t: Team, items: list[str]) -> list[str]:
    """supersedes for a note teammates read: an id of another team note becomes its file name, which hides it in
    every clone; anything else that looks like an id is refused, so no note id, nor the path some hold, lands in the
    repository. Each item is first reduced to the one line render() would write."""
    prefix = safe_name(t.namespace) + ":"
    out = []
    for raw in items:
        s = " ".join("".join(c if c.isprintable() else " " for c in str(raw)).split())
        if not s:
            continue
        if s.startswith(prefix) and ID.fullmatch(s):
            out.append(Path(s.split("/", 1)[1]).stem)
        elif ID.search(s) or (":" in s and "/" in s):
            raise ValueError(f"supersedes {s!r} looks like the id of a note outside this project's team notes; a "
                             "team note can only replace another team note, by its id or file name")
        else:
            out.append(s)   # a file name or title, matched within the team namespace
    return out


def _unsafe(path: Path, why: str, code: int = errno.ELOOP) -> Unsafe:
    return Unsafe(code, why, os.fsdecode(path))


_FLAGS = os.O_RDONLY
for _name in ("O_BINARY", "O_NOFOLLOW", "O_NONBLOCK", "O_CLOEXEC"):
    _FLAGS |= getattr(os, _name, 0)
_LINKED = (errno.ELOOP, errno.EMLINK, errno.ENOTDIR)   # O_NOFOLLOW met a link (ENOTDIR: in place of a folder)
_BY_FOLDER = hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY") and os.open in os.supports_dir_fd


def read_note(path: Path, root: Path) -> bytes:
    """A team note's bytes, read only from a plain file below root with no link on the way, of at most
    MAX_NOTE_BYTES. Raises Unsafe otherwise. On POSIX each folder is opened from the one before without following a
    link, so a folder swapped for a link at any moment is refused. Windows has no such open: each part is checked,
    and the file opened must be the one checked, which leaves only a folder swapped between those two steps."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        raise _unsafe(path, "not inside its project") from None
    if not rel.parts:
        raise _unsafe(path, "not inside its project")
    if _BY_FOLDER:
        return _read_by_folder(path, root, rel.parts)
    for i in range(1, len(rel.parts)):
        st = os.lstat(root.joinpath(*rel.parts[:i]))
        if _is_link(st) or not stat.S_ISDIR(st.st_mode):
            raise _unsafe(path, "a link on the way; team notes must be plain files")
    before = os.lstat(path)
    if _is_link(before) or not stat.S_ISREG(before.st_mode):
        raise _unsafe(path, "a link or not a regular file; team notes must be plain files")
    try:
        fd = os.open(path, _FLAGS)
    except OSError as e:
        if e.errno in _LINKED:
            raise _unsafe(path, "a link; team notes must be plain files") from None
        raise
    try:
        after = os.fstat(fd)
        if (after.st_dev, after.st_ino) != (before.st_dev, before.st_ino):
            raise _unsafe(path, "changed while it was opened")
        return _read_capped(path, fd, after)
    finally:
        os.close(fd)


def _read_by_folder(path: Path, root: Path, parts: tuple[str, ...]) -> bytes:
    folder = os.open(root, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_CLOEXEC", 0))
    try:
        try:
            for part in parts[:-1]:
                below = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0),
                                dir_fd=folder)
                os.close(folder)
                folder = below
            fd = os.open(parts[-1], _FLAGS, dir_fd=folder)
        except OSError as e:
            if e.errno in _LINKED:
                raise _unsafe(path, "a link on the way or in place of the note; team notes must be plain files") \
                    from None
            raise
    finally:
        os.close(folder)
    try:
        return _read_capped(path, fd, os.fstat(fd))
    finally:
        os.close(fd)


def _read_capped(path: Path, fd: int, st: os.stat_result) -> bytes:
    if not stat.S_ISREG(st.st_mode):
        raise _unsafe(path, "not a regular file; team notes must be plain files")
    chunks, left = [], MAX_NOTE_BYTES + 1
    while left > 0:
        chunk = os.read(fd, left)
        if not chunk:
            break
        chunks.append(chunk)
        left -= len(chunk)
    data = b"".join(chunks)
    if len(data) > MAX_NOTE_BYTES:
        raise _unsafe(path, f"over {MAX_NOTE_BYTES // 1024:,} KB, left out", errno.EFBIG)
    return data


def root_of(data_dir: Path, namespace: str, path: Path) -> Path | None:
    """The registered project folder a team note's path lies in."""
    return next((r for r, ns in load_registry(data_dir).items() if ns == namespace and path.is_relative_to(r)), None)
