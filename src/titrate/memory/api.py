"""What the rest of Titrate calls: the memory tools, importing a knowledge-mcp store, and a read-only overview.

Memory's methods return the same payloads as knowledge-mcp's MCP tools, so a client sees no difference.
"""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path

from ..project import ProjectError
from . import namespaces as nsmod
from . import notes, team, usage
from .settings import GLOBAL, Config, is_namespace_folder, shown, source_key, unsafe_name
from .store import SCHEMA_VERSION, TRANSIENT_ERRORS, LockedError, Store, exposed, file_lock, fs_now, iter_markdown

WRITE_WAIT = 3.0     # seconds; another stdio server holds the writer lock only for one write or refresh
LOOP_SECONDS = 300   # background refresh and backup check, as knowledge-mcp


class Memory:
    """One open store. Takes the writer lock unless take_lock is False (then read only, beside a running writer)."""

    def __init__(self, cfg: Config, *, take_lock: bool = True, check: bool = True) -> None:
        self.cfg = cfg
        self.store = Store(cfg, take_lock=take_lock, check=check)

    def close(self) -> None:
        self.store.close()

    def _scope(self, project_dir: str | None, namespaces: list[str] | None) -> list[str]:
        vis, shared = nsmod.scope(self.cfg, project_dir, namespaces)
        if shared and shared.root not in self.store.teams:
            self.store.teams.add(shared.root)
            self.store._last_refresh = float("-inf")  # index the project's team notes before this answer
        return vis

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
              tags: list[str] | None = None, description: str | None = None, team: bool = False) -> dict:
        """Save a new note in the current project, in global with global_note, or with team in the team notes
        folder the project's titrate.toml names, for the user to review and commit. Never edits or deletes."""
        if team and (global_note or not project_dir):
            raise ValueError("a team note needs project_dir and cannot also be a global note")
        if not global_note and not project_dir:
            raise ValueError("pass project_dir for a project note, or global_note=true for a global one")
        shared = team_of(project_dir) if team else None
        if shared:
            ns = shared.namespace
            self.store.teams.add(shared.root)
        else:
            ns = GLOBAL if global_note else nsmod.resolve(self.cfg, project_dir)
        meta = {"description": (description or "").strip(), "type": type or "", "owner": owner or "",
                "supersedes": list(supersedes or []), "tags": list(tags or [])}
        return {"namespace": ns, **self.store.write(ns, title, body, meta, shared=shared)}

    def status(self, project_dir: str | None = None) -> dict:
        """Note counts for the visible namespaces, free disk space, backup health and this directory's namespace."""
        vis = self._scope(project_dir, None)
        free, warnings = self.store.disk_check()
        # the reason stays out of a scoped answer: it may name another project's files
        recovered = "index rebuilt from the notes at startup" if self.store.recovered else None
        return {"namespace": nsmod.resolve(self.cfg, project_dir), "counts": self.store.counts(vis),
                "free_gb": round(free, 1), "warnings": warnings, "recovered": recovered,
                **self.store.health(vis)}


def team_of(project_dir: str) -> team.Team:
    """The team notes the project around project_dir declares; ValueError saying how to set one up or why they
    cannot be used."""
    try:
        shared = team.find(nsmod.project_dir(project_dir))
    except ProjectError as e:
        raise ValueError(f"{e}; fix it in the project's {team.PROJECT_FILE}") from None
    if shared is None:
        raise ValueError(f"this project has no team notes folder: add [memory] notes = \"docs/notes\" to the "
                         f"{team.PROJECT_FILE} at its root, or write without team")
    return shared


def _log(message: str) -> None:
    try:
        print(f"titrate: {message}", file=sys.stderr, flush=True)
    except (OSError, ValueError):  # stderr gone: the background thread must keep going
        pass


def _damage(e: BaseException | None) -> bool:
    """index.db itself is bad (not busy, full or short of memory), so only the full checks, which rebuild it, help."""
    if not isinstance(e, sqlite3.DatabaseError):
        return False
    return ((getattr(e, "sqlite_errorcode", None) or 0) & 0xFF) not in TRANSIENT_ERRORS


class ServerMemory:
    """Memory behind `titrate mcp`, with Memory's methods.

    hold: keep the writer lock for the server's lifetime, as knowledge-mcp does; for one HTTP server shared by every
    AI tool. Otherwise each AI tool runs its own stdio server, so a server takes the lock only around a write or a
    refresh, opening the store for that one call, and several servers (and knowledge-mcp) share one store. Reads
    always use a read-only view of the index; while another program holds the lock, the holder keeps it current.
    Backups run outside the writer lock, so a write never waits for one.
    """

    def __init__(self, cfg: Config, *, hold: bool = False) -> None:
        self.cfg = cfg
        self._mu = threading.Lock()  # one writer section at a time in this process
        self._stop = threading.Event()
        self._checked = False  # the full integrity checks ran once in this process
        self._refreshed = float("-inf")
        self._warnings: list[tuple[str, str]] = []
        self._recovered: str | None = None
        self._problems: dict[str, str | None] = {}
        self._held: Memory | None = None
        self._teams: set[Path] = set()  # team project folders, shared with every store this server opens
        self._usage = usage.Recorder(cfg)
        if hold:
            self._held = self._take(time.monotonic() + WRITE_WAIT)
            if self._held is None:
                raise LockedError(f"another program holds {self._lock_file()}, probably knowledge-mcp or another "
                                  "`titrate mcp --http`; stop it, or run `titrate mcp` without --http")

    def _lock_file(self) -> str:
        return shown(self.cfg.data_dir / "writer.lock")

    def _report(self, what: str, problem: str | None) -> None:
        """A lasting problem is logged once, not every round, and its end once too."""
        if problem and problem != self._problems.get(what):
            _log(f"memory {what} failed: {problem}")
        elif not problem and self._problems.get(what):
            _log(f"memory {what} works again")
        self._problems[what] = problem

    def _take(self, deadline: float) -> Memory | None:
        while True:
            try:
                mem = Memory(self.cfg, check=not self._checked)
            except LockedError:
                if time.monotonic() >= deadline:
                    return None
                time.sleep(0.1)
                continue
            self._checked = True
            mem.store.teams = self._teams
            if mem.store.recovered:
                self._recovered = mem.store.recovered
                _log(f"memory {mem.store.recovered}")
            return mem

    def _note_damage(self, e: BaseException | None) -> bool:
        """After damage to index.db, the next locked open runs the full checks again, and they rebuild it."""
        if not _damage(e):
            return False
        if self._checked:
            _log(f"memory index damaged ({type(e).__name__}: {e}); checking and rebuilding it")
        self._checked = False
        self._refreshed = float("-inf")
        return True

    @contextlib.contextmanager
    def _writer(self, wait: float = 0):
        """Memory holding the writer lock, or None when the lock stayed busy for `wait` seconds."""
        deadline = time.monotonic() + wait
        if not self._mu.acquire(timeout=wait):
            yield None
            return
        try:
            mem = None
            try:
                if self._held is not None and not self._checked:  # damaged: reopen it with the full checks
                    self._held.close()
                    self._held = self._take(deadline)
                    if self._held is None:
                        _log("memory: another program took the writer lock while the index was reopened; "
                             "this server now takes it only around writes")
                mem = self._held or self._take(deadline)
                yield mem
            except Exception as e:
                self._note_damage(e)
                raise
            finally:
                if mem is not None:
                    self._note_damage(mem.store.refresh_error)
                    if mem is not self._held:
                        self._warnings = mem.store.index_warnings
                        mem.close()
        finally:
            self._mu.release()

    def _refresh(self) -> None:
        """Bring the index in line with the notes when the lock is free; any problem leaves it as it stands."""
        try:
            with self._writer() as mem:
                if mem is None:
                    return  # another program holds the lock and keeps the index current
                problem = mem.store._safe_refresh(force=True).get("error")
        except Exception as e:  # e.g. SQLITE_BUSY, or Windows refusing to move aside an index others have open
            problem = f"{type(e).__name__}: {e}"
        if not problem:
            self._refreshed = time.monotonic()
        self._report("refresh before a read", problem and f"{problem}; reading the index as it stands")

    def _read(self, name: str, *args, **kw):
        try:
            return self._read_once(name, *args, **kw)
        except sqlite3.DatabaseError as e:
            if not self._note_damage(e):
                raise
        self._refresh()  # the full checks rebuild the index from the notes
        return self._read_once(name, *args, **kw)

    def _read_once(self, name: str, *args, **kw):
        if self._held is not None:
            return getattr(self._held, name)(*args, **kw)  # it refreshes itself every refresh_seconds
        if time.monotonic() - self._refreshed >= self.cfg.refresh_seconds:
            self._refresh()
        mem = Memory(self.cfg, take_lock=False)  # read only, so it never refreshes a second time
        try:
            mem.store.index_warnings, mem.store.recovered = self._warnings, self._recovered
            return getattr(mem, name)(*args, **kw)
        finally:
            mem.close()

    def _see(self, project_dir: str | None) -> None:
        """A project's team notes join the index on the first call from inside it."""
        try:
            shared = team.find(nsmod.project_dir(project_dir), check=False) if project_dir else None
        except (OSError, ValueError):
            return  # the call itself reports a bad project_dir
        if shared and shared.root not in self._teams:
            self._teams.add(shared.root)
            self._refreshed = float("-inf")
            if self._held is not None:   # it refreshes itself, so it must learn of the new team too
                self._held.store._last_refresh = float("-inf")

    def search(self, query: str, project_dir: str | None = None, *args, **kw) -> dict:
        self._see(project_dir)
        out = self._read("search", query, project_dir, *args, **kw)
        self._count("searched", [r["id"] for r in out.get("results", ())])
        return out

    def get(self, id: str, project_dir: str | None = None, *args, **kw) -> dict:
        self._see(project_dir)
        out = self._read("get", id, project_dir, *args, **kw)
        self._count("opened", [out.get("id")])
        return out

    def _count(self, kind: str, ids: list) -> None:
        """Only ids and times, never the query. A usage problem never fails the tool call, and a count lost to a
        busy usage.db is neither logged nor read as the end of an earlier problem."""
        try:
            if not self._usage.record(kind, ids):
                return
            problem = None
        except Exception as e:
            problem = f"{type(e).__name__}: {e}"
        self._report("usage count", problem)

    def harvest(self) -> None:
        """Keep recall's pointers from the hook's seen files, which are deleted after a week."""
        try:
            from ..router import cache_dir

            self._usage.harvest(cache_dir())
            problem = None
        except Exception as e:
            problem = f"{type(e).__name__}: {e}"
        self._report("usage harvest", problem)

    def recent(self, project_dir: str | None = None, *args, **kw) -> dict:
        self._see(project_dir)
        return self._read("recent", project_dir, *args, **kw)

    def status(self, project_dir: str | None = None, *args, **kw) -> dict:
        self._see(project_dir)
        return self._read("status", project_dir, *args, **kw)

    def write(self, title: str, body: str, project_dir: str | None = None, *args, **kw) -> dict:
        self._see(project_dir)
        args = (title, body, project_dir, *args)
        if self._held is not None:
            return self._held.write(*args, **kw)
        with self._writer(WRITE_WAIT) as mem:
            if mem is None:
                raise LockedError(
                    f"memory is busy: {self._lock_file()} has been held for over {WRITE_WAIT:g} seconds, probably by "
                    "knowledge-mcp or a `titrate mcp --http` server using the same notes, by a `titrate memory` "
                    "command such as rebuild or backup, or by a Titrate server indexing many new notes. The note was "
                    "not saved; search and read still work.")
            out = mem.write(*args, **kw)
            self._refreshed = time.monotonic()
            return out

    def tick(self) -> None:
        """One round of knowledge-mcp's background loop: refresh the index, then back up and drill when one is due."""
        self.harvest()
        with self._writer() as mem:
            if mem is None:
                return  # whoever holds the lock refreshes and backs up
            try:
                started = fs_now(self.cfg.data_dir)  # before the refresh the backup below relies on
                out = mem.store.scheduled_refresh(force=True)
                problem = out.get("error") or out.get("skipped")
            except Exception as e:  # keep serving; every read still refreshes on its own
                out, problem = {}, f"{type(e).__name__}: {e}"
        self._report("refresh", problem)
        if problem:
            return  # a backup now would snapshot an index that may be stale, and its drill could still pass
        self._refreshed = time.monotonic()
        if any(out.get(k) for k in ("added", "changed", "removed")):
            _log(f"memory index: {out['added']} added, {out['changed']} changed, {out['removed']} removed")
        if self.cfg.backup_every_hours > 0:
            self._backup(started)

    def _backup(self, started: float) -> None:
        """Backup and drill when one is due, from a read-only view just refreshed, so writes never wait for it.
        started (taken before that refresh) keeps the drill as strict as a lock holder's. backup.lock lets one
        Titrate process back up at a time; the others skip the round."""
        try:
            with file_lock(self.cfg.data_dir / "backup.lock") as mine:
                if not mine:
                    return
                reader = Memory(self.cfg, take_lock=False)
                try:
                    done = reader.store.maybe_backup(self.cfg.backup_every_hours, started)
                finally:
                    reader.close()
            if done:
                _log(f"memory backup: {json.dumps(done)}")
        except Exception as e:  # the next round retries, and status shows the warning
            _log(f"memory backup failed: {type(e).__name__}: {e}")

    def start(self) -> None:
        threading.Thread(target=self._loop, name="titrate-memory", daemon=True).start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as e:  # e.g. the data folder vanished; try again next round
                _log(f"memory background round failed: {type(e).__name__}: {e}")
            self._stop.wait(LOOP_SECONDS)

    def close(self) -> None:
        """Stops the background loop and closes a held store and its lock. A backup in progress uses its own
        read-only view and is not waited for: one cut short leaves only temp files, swept later, and runs again."""
        self._stop.set()
        self._usage.close()
        with self._mu:
            if self._held is not None:
                self._held.close()
                self._held = None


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
    """On or off, recall, note count and index health, for doctor. Opens the index read only; never fails."""
    out = {"enabled": cfg.enabled, "recall": cfg.enabled and cfg.recall, "data_dir": str(cfg.data_dir), "notes": None,
           "index": "missing"}
    if not cfg.enabled:
        return out
    if warning := exposed(cfg.data_dir):
        out["exposed"] = warning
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
