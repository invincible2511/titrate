"""What the rest of Titrate calls: the memory tools, importing a knowledge-mcp store, and a read-only overview.

Memory's methods return the same payloads as knowledge-mcp's MCP tools, so a client sees no difference.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from . import namespaces as nsmod
from . import notes
from .settings import GLOBAL, Config, is_namespace_folder, shown, source_key, unsafe_name
from .store import SCHEMA_VERSION, Store, iter_markdown


class Memory:
    """One open store. Takes the writer lock unless take_lock is False (then read only, beside a running writer)."""

    def __init__(self, cfg: Config, *, take_lock: bool = True) -> None:
        self.cfg = cfg
        self.store = Store(cfg, take_lock=take_lock)

    def close(self) -> None:
        self.store.close()

    def _scope(self, project_dir: str | None, namespaces: list[str] | None) -> list[str]:
        return nsmod.visible(self.cfg, project_dir, namespaces)

    def search(self, query: str, project_dir: str | None = None, limit: int = 10, type: str | None = None,
               include_superseded: bool = False, namespaces: list[str] | None = None) -> dict:
        """Keyword search (BM25) over notes in the current project and global. `namespaces` adds others on purpose."""
        vis = self._scope(project_dir, namespaces)
        return {"namespaces": vis, "results": self.store.search(query, vis, limit, type, include_superseded)}

    def get(self, id: str, project_dir: str | None = None, namespaces: list[str] | None = None) -> dict:
        """Full text of one note by the id a search or recent call returned. LookupError when it is not visible."""
        return self.store.get(id, self._scope(project_dir, namespaces))

    def recent(self, project_dir: str | None = None, limit: int = 10) -> dict:
        """Most recently changed notes in the current project and global."""
        vis = self._scope(project_dir, None)
        return {"namespaces": vis, "results": self.store.recent(vis, limit)}

    def write(self, title: str, body: str, project_dir: str | None = None, global_note: bool = False,
              type: str | None = None, owner: str | None = None, supersedes: list[str] | None = None,
              tags: list[str] | None = None, description: str | None = None) -> dict:
        """Save a new note in the current project, or in global with global_note. Never edits or deletes."""
        if not global_note and not project_dir:
            raise ValueError("pass project_dir for a project note, or global_note=true for a global one")
        ns = GLOBAL if global_note else nsmod.resolve(self.cfg, project_dir)
        meta = {"description": (description or "").strip(), "type": type or "", "owner": owner or "",
                "supersedes": list(supersedes or []), "tags": list(tags or [])}
        return {"namespace": ns, **self.store.write(ns, title, body, meta)}

    def status(self, project_dir: str | None = None) -> dict:
        """Note counts for the visible namespaces, free disk space, backup health and this directory's namespace."""
        vis = self._scope(project_dir, None)
        free, warnings = self.store.disk_check()
        # the reason stays out of a scoped answer: it may name another project's files
        recovered = "index rebuilt from the notes at startup" if self.store.recovered else None
        return {"namespace": nsmod.resolve(self.cfg, project_dir), "counts": self.store.counts(vis),
                "free_gb": round(free, 1), "warnings": warnings, "recovered": recovered,
                **self.store.health(vis)}


def is_store(folder: Path) -> bool:
    """A knowledge-mcp (or Titrate memory) data folder: notes/ beside index.db, or notes/global."""
    return (folder / "notes").is_dir() and ((folder / "index.db").is_file() or (folder / "notes" / GLOBAL).is_dir())


_REMOTE = re.compile(r"[\w.-]*\w[\w.-]*(/[\w.-]*\w[\w.-]*)+")  # host/owner/repo, as namespaces.project_key
_ID = re.compile(r"([^:/]+):([A-Za-z0-9_-]*)-[0-9a-f]{10}/(.+)")
_FRONT = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?", re.S)


def _move_ids(data: bytes, folder_keys: dict[str, str], known: set[tuple[str, str]]) -> bytes:
    """Point `supersedes` ids at the copies: an id holds a hash of its notes folder's path, which differs here."""
    text = data.decode("utf-8", "surrogateescape")
    m = _FRONT.match(text)
    if not m:
        return data
    head = m.group(0)
    for old in notes.parse(text, "").supersedes:
        hit = _ID.fullmatch(old)
        if not hit or (hit[1], hit[3]) not in known:
            continue
        new = f"{hit[1]}:{folder_keys[hit[1]]}/{hit[3]}"
        if hit[2] == folder_keys[hit[1]].rsplit("-", 1)[0] and new != old:
            head = head.replace(old, new)
    return data if head == m.group(0) else (head + text[m.end():]).encode("utf-8", "surrogateescape")


def import_notes(cfg: Config, source: str | Path) -> dict:
    """Copy the notes of a knowledge-mcp data folder into this store, then index them. Never changes the source.

    A note already here with the same name and content counts as unchanged, so running it again adds nothing; one
    with the same name and different content is left as it is and listed under conflicts.
    """
    src = Path(source).expanduser().resolve()
    if src == cfg.data_dir.resolve():
        raise ValueError(f"{shown(src)} is already this memory store")
    if not is_store(src):
        raise ValueError(f"{shown(src)} is not a knowledge-mcp data folder (one with notes/ beside index.db)")
    target = cfg.data_dir / "notes"
    folders, skipped = [], []
    for d in sorted((src / "notes").iterdir()):
        if d.name.startswith("."):
            continue
        if not d.is_dir():
            if d.suffix == ".md":
                skipped.append(f"{shown(d)}: not in a namespace folder")
        elif is_namespace_folder(d.name):
            folders.append(d)
        else:
            skipped.append(f"{shown(d)}: not a namespace folder")
    errors: list[OSError] = []
    found = {d.name: list(iter_markdown(d, errors)) for d in folders}
    skipped += [f"{shown(e.filename or '?')}: {e.strerror or e}" for e in errors]
    known = {(name, rel) for name, files in found.items() for rel, _ in files}
    keys = {name: source_key(target / name) for name in found}
    copied = unchanged = 0
    conflicts: list[str] = []
    for name, files in found.items():
        for rel, p in files:
            dst = target / name / rel
            try:
                data = _move_ids(p.read_bytes(), keys, known)
                if dst.exists():
                    same = dst.read_bytes() == data
                elif notes.copy_new(data, dst, p.stat().st_mtime_ns):
                    copied += 1
                    continue
                else:
                    same = False
            except OSError as e:
                skipped.append(f"{shown(p)}: {e.strerror or e}")
                continue
            if same:
                unchanged += 1
            else:
                conflicts.append(f"{name}/{rel}")
    try:
        store = Store(cfg)
    except Exception as e:  # e.g. a running server holds the lock: it indexes the copies on its next refresh
        indexed = {"error": f"{type(e).__name__}: {e}"}
    else:
        try:
            indexed = store.refresh(force=True)
        finally:
            store.close()
    # knowledge-mcp's [projects.X] tables are not copied; without one, nothing maps a folder to such a namespace
    unmatched = sorted(ns for ns in (unsafe_name(name) for name, files in found.items() if files)
                       if ns != GLOBAL and ns not in cfg.projects and not _REMOTE.fullmatch(ns))
    return {"source": str(src), "copied": copied, "unchanged": unchanged, "conflicts": conflicts,
            "skipped": skipped, "unmatched": unmatched, "indexed": indexed}


def overview(cfg: Config) -> dict:
    """On or off, note count and index health, for doctor. Opens the index read only; never fails."""
    out = {"enabled": cfg.enabled, "data_dir": str(cfg.data_dir), "notes": None, "index": "missing"}
    if not cfg.enabled:
        return out
    try:
        if not cfg.db_path.exists():
            return out
        db = sqlite3.connect(f"{cfg.db_path.as_uri()}?mode=ro", uri=True)
        try:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                out["index"] = "damaged"
            elif db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                out["index"] = "old format"
            else:
                out["notes"] = db.execute("SELECT count(*) FROM notes").fetchone()[0]
                out["index"] = "ok"
        finally:
            db.close()
    except Exception as e:  # doctor only reports
        out["index"] = f"unreadable ({type(e).__name__})"
    return out
