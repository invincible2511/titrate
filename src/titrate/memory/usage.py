"""How much each note is used: per id, how often recall pointed to it, memory_search returned it and a note was
opened (memory_get, or `titrate memory read get`), and when. Only ids, counts and times are kept, never a prompt or a
query.

usage.db sits in the data folder apart from index.db, which is rebuilt from the notes while this cannot be. Nothing
here changes, hides or deletes a note: usage only lowers a long-unopened note's rank a little and feeds
`titrate memory review`. The recall hook reads the fading rule from here, so this imports only what the hook already
has loaded.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path

FILE = "usage.db"
SEEN_PREFIX = "memory:"   # hooks.MEMORY_SEEN; hooks imports the router, too much for the recall hook's path
DAY = 86400
KEEP_DAYS = 90            # pointer events are kept this long, for the ledger and so a seen file is never counted twice
# A faded note's bm25 score is multiplied by this (bm25 is negative, lower is better), so it still outranks a fresh
# note whose match is 25% weaker. Bounded on purpose: fading reorders close matches and never hides a note.
FADE = 0.8
COUNT_WAIT = 0.2          # seconds a count waits for another writer; a lost count costs nothing
HARVEST_WAIT = 2.0        # the background loop can wait longer
SCHEMA = (
    "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS usage(id TEXT PRIMARY KEY, pointed INTEGER NOT NULL DEFAULT 0,"
    " searched INTEGER NOT NULL DEFAULT 0, opened INTEGER NOT NULL DEFAULT 0,"
    " last_pointed REAL, last_searched REAL, last_opened REAL) WITHOUT ROWID",
    "CREATE TABLE IF NOT EXISTS pointers(id TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(id, at)) WITHOUT ROWID",
)
KINDS = ("pointed", "searched", "opened")


class Changed(RuntimeError):
    """A writer opened usage.db while it was read as unchanging; the read may be torn."""


def path(cfg) -> Path:
    return cfg.data_dir / FILE


def busy(e: BaseException) -> bool:
    return isinstance(e, sqlite3.OperationalError) and (
        (getattr(e, "sqlite_errorcode", 0) or 0) & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def _state(p: Path) -> tuple:
    def one(f):
        try:
            st = os.stat(f)
            return st.st_size, st.st_mtime_ns
        except FileNotFoundError:
            return None

    return one(p), one(f"{p}-wal")


def read(p: Path, work, timeout: float = 1.0):
    """work(db) on a read-only view that never creates a file, or None when there is no usage.db. As recall reads
    index.db: with no -wal file (no writer), as immutable, then Changed if a writer appeared meanwhile; with one,
    with SQLite's normal WAL locking."""
    before = _state(p)
    if before[0] is None:
        return None
    immutable = before[1] is None
    ro = "mode=ro&immutable=1" if immutable else "mode=ro"
    db = sqlite3.connect(f"{p.as_uri()}?{ro}", uri=True, isolation_level=None, timeout=max(0.0, timeout))
    try:
        out = work(db)
    finally:
        db.close()
    if immutable and _state(p) != before:
        raise Changed("usage.db changed while it was read")
    return out


def fade_rule(cfg, now: float | None = None, timeout: float = 1.0):
    """factor(id, mtime_ns) for ranking: FADE for a note unchanged for fade_days and never opened while usage was
    measured, for at least fade_days; else 1. None when nothing can fade yet. Never raises."""
    days = getattr(cfg, "fade_days", 0)
    if days <= 0:
        return None
    cutoff = (now or time.time()) - days * DAY

    def work(db):
        row = db.execute("SELECT value FROM meta WHERE key = 'since'").fetchone()
        if not row or row[0] > cutoff:
            return None   # not measured long enough to call any note unused
        return {r[0] for r in db.execute("SELECT id FROM usage WHERE opened > 0")}

    try:
        opened = read(path(cfg), work, timeout)
    except Exception:
        return None
    if opened is None:
        return None
    cutoff_ns = cutoff * 1e9

    def factor(nid: str, mtime_ns: int | None) -> float:
        return 1.0 if nid in opened or (mtime_ns or 0) >= cutoff_ns else FADE

    return factor


def seen_pointers(cache: Path, newer_than: float = 0.0):
    """(id, time) of each note pointer in the hook's per-session seen files: the hook's own record of what it showed,
    once per note and session. Files last written before newer_than are skipped."""
    try:
        files = list(cache.glob("seen-*.json"))
    except OSError:
        return
    for f in files:
        try:
            if f.stat().st_mtime < newer_than:
                continue
            seen = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for key, at in (seen.items() if isinstance(seen, dict) else ()):
            if (isinstance(key, str) and key.startswith(SEEN_PREFIX) and len(key) > len(SEEN_PREFIX)
                    and isinstance(at, (int, float)) and not isinstance(at, bool)):
                yield key[len(SEEN_PREFIX):], float(at)


def _bump(db: sqlite3.Connection, kind: str, nid: str, at: float) -> None:
    last = f"last_{kind}"
    db.execute(f"INSERT INTO usage(id, {kind}, {last}) VALUES (?, 1, ?) ON CONFLICT(id) DO UPDATE SET"
               f" {kind} = {kind} + 1, {last} = MAX(COALESCE({last}, 0), excluded.{last})", (nid, at))


class Recorder:
    """Writes usage.db over one connection, kept open by a server: no open and close per count, and its -wal file
    stays, so readers elsewhere use WAL locking instead of an immutable read. No writer.lock: SQLite's own locking
    is enough for counters. Raises on problems other than another writer being busy, which only loses a count."""

    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._db: sqlite3.Connection | None = None
        self._mu = threading.Lock()

    def _conn(self) -> sqlite3.Connection:
        if self._db is None:
            self.cfg.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            # created private before SQLite opens it, so its -wal and -shm files get the same mode
            try:
                os.close(os.open(path(self.cfg), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            except OSError:
                pass   # it exists, or SQLite reports the problem
            db = sqlite3.connect(path(self.cfg), isolation_level=None, check_same_thread=False, timeout=COUNT_WAIT)
            try:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA synchronous=NORMAL")   # a count lost to a power cut costs nothing
                self._tx(db, lambda: [db.execute(s) for s in SCHEMA]
                         + [db.execute("INSERT OR IGNORE INTO meta VALUES ('since', ?)", (time.time(),))])
            except BaseException:
                db.close()
                raise
            self._db = db
        return self._db

    @staticmethod
    def _tx(db: sqlite3.Connection, work) -> None:
        db.execute("BEGIN IMMEDIATE")
        try:
            work()
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise

    def _write(self, wait: float, work) -> bool:
        """work(db) in one short transaction; False when another writer held usage.db for `wait` seconds."""
        with self._mu:
            try:
                db = self._conn()
                db.execute(f"PRAGMA busy_timeout={int(wait * 1000)}")
                self._tx(db, lambda: work(db))
                return True
            except sqlite3.Error as e:
                if busy(e):
                    return False
                self._close()   # reopen on the next call, e.g. after the file was replaced
                raise

    def record(self, kind: str, ids, now: float | None = None) -> bool:
        """Count one search hit ("searched") or one open ("opened") per id."""
        if kind not in KINDS[1:]:
            raise ValueError(kind)
        ids = list(dict.fromkeys(i for i in ids if isinstance(i, str) and i))
        if not ids:
            return True
        at = now or time.time()
        return self._write(COUNT_WAIT, lambda db: [_bump(db, kind, nid, at) for nid in ids])

    def harvest(self, cache: Path, now: float | None = None) -> int:
        """Copy new pointers from the seen files (deleted after a week) into usage.db; the number added. The files
        are read before the write starts, so other writers never wait on that."""
        now = now or time.time()
        horizon = now - KEEP_DAYS * DAY
        try:
            with self._mu:
                row = self._conn().execute("SELECT value FROM meta WHERE key = 'harvested'").fetchone()
        except sqlite3.Error as e:
            if busy(e):
                return 0   # the next round tries again
            raise
        # a minute of slack for file times that tick coarsely or lag the clock
        found = [(nid, at) for nid, at in seen_pointers(cache, (row[0] - 60) if row else 0.0) if at >= horizon]
        added = 0

        def work(db: sqlite3.Connection) -> None:
            nonlocal added
            added = 0
            for nid, at in found:
                if db.execute("INSERT OR IGNORE INTO pointers VALUES (?, ?)", (nid, at)).rowcount:
                    _bump(db, "pointed", nid, at)
                    added += 1
            db.execute("DELETE FROM pointers WHERE at < ?", (horizon,))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('harvested', ?)", (now,))

        self._write(HARVEST_WAIT, work)
        return added

    def _close(self) -> None:
        if self._db is not None:
            try:
                self._db.close()
            finally:
                self._db = None

    def close(self) -> None:
        with self._mu:
            self._close()


def record(cfg, kind: str, ids, now: float | None = None) -> bool:
    """One count from a short-lived process, such as `titrate memory read get`."""
    r = Recorder(cfg)
    try:
        return r.record(kind, ids, now)
    finally:
        r.close()
