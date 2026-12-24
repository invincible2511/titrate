"""SQLite FTS5 index over the Markdown sources. The index is derived data and can always be rebuilt.

Schema, index format, ids, lock file and backup layout match knowledge-mcp, so one store can serve both.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

from . import notes
from .settings import GLOBAL, SKIP_DIRS, Config, Exclude, safe_name, shown, source_key

SCHEMA_VERSION = 4
# Bump when parsing or indexing a file changes: the lock holder then re-parses every note once, keeping the index.
INDEX_FORMAT = 3
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS notes(
  rowid INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, ns TEXT NOT NULL, path TEXT NOT NULL,
  stem TEXT, mtime_ns INTEGER, ctime_ns INTEGER, size INTEGER, sha TEXT,
  title TEXT, description TEXT, type TEXT, owner TEXT, date TEXT, supersedes TEXT, tags TEXT);
CREATE INDEX IF NOT EXISTS notes_ns ON notes(ns);
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(title, description, body, tags, tokenize='unicode61');
"""
INDEX_META_SQL = "CREATE TABLE IF NOT EXISTS index_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
# Errors of the environment, not of the file: fail the open and leave a healthy index where it is.
# CANTOPEN only while the files look usable (see _files_usable); otherwise it is permanent and the index is rebuilt.
TRANSIENT_ERRORS = {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_FULL, sqlite3.SQLITE_IOERR,
                    sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_NOMEM}
CONTRACTION_ENDINGS = frozenset({"s", "re", "ve", "ll", "d", "m"})


class DiskFullError(RuntimeError):
    pass


class LockedError(RuntimeError):
    pass


class ExcludedError(ValueError):
    pass


class SkippedName(OSError):
    """A listed file left out on purpose (its name cannot be stored); unlike a listing error it keeps no rows."""


def _lock(fd: int) -> bool:
    """Take the writer lock without waiting. flock on POSIX, as knowledge-mcp does, so the two exclude each other."""
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _unlock(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        with contextlib.suppress(OSError):
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)  # Windows may release a closed handle's lock only later
    os.close(fd)


@contextlib.contextmanager
def file_lock(path: Path):
    """True while this process holds an exclusive lock on path, False when another holder has it. Never waits."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    if not _lock(fd):
        os.close(fd)
        yield False
        return
    try:
        yield True
    finally:
        _unlock(fd)


def iter_markdown(src: Path, errors: list[OSError] | None = None, required: bool = False,
                  exclude: Exclude | None = None):
    """`required`: src is named in the config, so a missing one is an error (unmounted, renamed), not an empty source.
    Excluded files and folders are never yielded, listed or reported."""
    exclude = exclude or Exclude()
    try:
        is_file = src.is_file()
        is_dir = not is_file and src.is_dir()
    except OSError as e:  # e.g. a parent folder lost its search permission
        if errors is None:
            raise
        errors.append(e)
        return
    if is_file:
        if src.suffix == ".md" and not exclude.match(src.name, src):
            yield src.name, src
        return
    if not is_dir:
        if required and errors is not None:
            errors.append(OSError(errno.ENOENT, "configured source does not exist (not mounted?)", shown(src)))
        return
    if exclude.match_dir(None, src):
        return
    for root, dirs, files in os.walk(src, onerror=errors.append if errors is not None else None):
        base = Path(root)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS
                         and not exclude.match_dir((base / d).relative_to(src).as_posix(), base / d))
        for f in sorted(files):
            if f.endswith(".md") and not f.startswith("."):
                p = base / f
                rel = p.relative_to(src).as_posix()
                if exclude.match(rel, p):
                    continue
                try:
                    rel.encode("utf-8")
                except UnicodeError:  # e.g. unpacked from a Latin-1 archive; SQLite and JSON cannot carry the name
                    if errors is not None:
                        errors.append(SkippedName(errno.EILSEQ, "file name is not valid UTF-8", shown(p)))
                    continue
                yield rel, p


def id_prefix(ns: str, src: Path) -> str:
    """safe_name has no ':' and source_key has no '/', so ids never collide across namespaces or sources."""
    return f"{safe_name(ns)}:{source_key(src)}/"


def note_id(ns: str, src: Path, rel: str) -> str:
    return id_prefix(ns, src) + rel


def backup_path(cfg: Config, ns: str, src: Path, rel: str) -> Path:
    return cfg.backup_dir / "notes" / safe_name(ns) / source_key(src) / rel


# Filler words in symptom-style questions match almost every note and drown the real terms. Negations, ordering
# words, SQL/tech keywords and short words that are often names stay searchable.
STOP = frozenset(
    "an and are at be but by can could did does for had has have how me my of or our should so that the their them"
    " there these they this to was we were what which who why would you your".split())

# bm25 is negative (lower is better), so scaling it up lifts notes with a front-matter description: they were
# curated on purpose. Kept small so a dedicated uncurated note still beats a curated one that only mentions the term.
CURATED_BOOST = 2.0


def query_words(text: str) -> list[str]:
    words = re.findall(r"\w+(?:['\u2018\u2019]\w+)?", text, re.U)

    def term(w: str) -> str | None:
        stem, _, tail = w.replace("\u2018", "'").replace("\u2019", "'").partition("'")
        if tail and tail.lower() not in CONTRACTION_ENDINGS:
            return w  # a negation (can't) or a name (O'Reilly, l'index): one phrase term, "can't" -> "can" "t"
        # a possessive or contraction searches as its stem (Kafka's -> Kafka); upper case is an acronym
        return stem if stem.lower() not in STOP or stem.isupper() else None

    return [t for t in map(term, words) if t] or words


def fts_query(text: str, mode: str) -> str | None:
    words = query_words(text)
    if not words:
        return None
    return (" OR " if mode == "or" else " ").join(f'"{w}"' for w in words)


def _sha(p: Path) -> bytes:
    return hashlib.sha256(p.read_bytes()).digest()


def _err(p: Path | str, e: OSError) -> str:
    return f"{shown(p)}: {e.strerror or type(e).__name__}"


def backup_root_problem(cfg: Config) -> str | None:
    """Never created here: a missing mount must not quietly put the backups on the main disk."""
    b = cfg.backup_dir
    if not b:
        return "backup_dir is not configured"
    try:
        if not b.is_dir():
            return f"backup_dir {b} does not exist (not mounted?); create it once by hand"
    except OSError as e:  # EACCES, ENOTCONN on a dead network mount, EIO
        return f"backup_dir {b} is not reachable: {e.strerror or e}"
    return None


def fs_now(folder: Path) -> float:
    """Now by the file system's clock. File times tick more coarsely than time.time() (every few milliseconds), so a
    backup reads its start from the same clock: a note written just after it then never looks older than it."""
    fd, probe = tempfile.mkstemp(dir=folder, prefix=".snapshot-clock-", suffix=".db")  # swept like a snapshot
    try:
        return os.fstat(fd).st_mtime
    finally:
        os.close(fd)
        Path(probe).unlink(missing_ok=True)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _iso_ns(ns: int | None) -> str | None:
    """File mtime as ISO-8601 UTC; most notes carry no `date`, so the UI groups and sorts by this."""
    if not ns:
        return None
    return dt.datetime.fromtimestamp(ns / 1e9, tz=dt.timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, cfg: Config, *, take_lock: bool = True, check: bool = True):
        """check=False: skip the integrity checks and the leftover sweep of a locked open, for a process that already
        ran them and now reopens the store for each write."""
        self.cfg = cfg
        self._check = check
        cfg.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)  # index.db holds every note's full text
        self._mu = threading.RLock()
        self._lock_fd = None
        if take_lock:
            self._lock_fd = os.open(cfg.data_dir / "writer.lock", os.O_RDWR | os.O_CREAT, 0o600)
            if not _lock(self._lock_fd):
                os.close(self._lock_fd)
                self._lock_fd = None
                raise LockedError(f"another process (a Titrate or knowledge-mcp server) holds "
                                  f"{shown(cfg.data_dir / 'writer.lock')}")
        self.recovered: str | None = None
        self.index_warnings: list[str] = []
        self.refresh_error: Exception | None = None  # from the last refresh that failed quietly
        try:
            self.db = self._open()
            if self.locked and check:
                self._sweep_leftovers()
        except BaseException:
            if self._lock_fd is not None:
                _unlock(self._lock_fd)
                self._lock_fd = None
            raise
        self._last_refresh = 0.0

    def _sweep_leftovers(self) -> None:
        """Temp files a crash left behind (older than a day, so never one in use)."""
        old = time.time() - 86400
        tmp = f"{notes.TMP_PREFIX}*.tmp"
        # data_dir is ours alone; write folders may be the user's, so only our own prefix is touched there
        jobs = [(self.cfg.data_dir, ".snapshot-*.db"), (self.cfg.data_dir, tmp)]
        jobs += [(d, tmp) for ns in self.cfg.all_namespaces()[0]
                 for d in {self.cfg.write_dir(ns), self.cfg.data_dir / "notes" / safe_name(ns)}]
        for d, pattern in jobs:
            with contextlib.suppress(OSError):  # an unreachable folder is reported by refresh, not here
                for f in d.glob(pattern):
                    with contextlib.suppress(OSError):
                        if f.stat().st_ctime < old:  # ctime: copy_durable backdates the mtime of a copy in flight
                            f.unlink()

    @property
    def locked(self) -> bool:
        return self._lock_fd is not None

    # --- open, integrity, schema -------------------------------------------------------------
    @staticmethod
    def _connect(path: Path) -> sqlite3.Connection:
        db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            db.execute("PRAGMA busy_timeout=10000")  # first: switching to WAL needs a lock too
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
        except BaseException:
            db.close()
            raise
        return db

    @staticmethod
    def _files_usable(path: Path) -> bool:
        """index.db and any -wal/-shm are regular files we may read and write (else CANTOPEN would never clear)."""
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(path) + suffix)
            if suffix and not os.path.lexists(p):
                continue
            if not p.is_file() or not os.access(p, os.R_OK | os.W_OK):
                return False
        return True

    def _open(self) -> sqlite3.Connection:
        path = self.cfg.db_path
        if not self.locked:
            # a reader beside a running server: read-only, never creates, moves or rewrites a file
            if not path.exists():
                db = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
                db.executescript(SCHEMA_SQL)
                return db
            db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, check_same_thread=False,
                                 isolation_level=None)
            db.execute("PRAGMA busy_timeout=10000")
            return db
        if path.exists() and not self._check:
            db = None
            with contextlib.suppress(sqlite3.DatabaseError):  # any doubt: run the full checks below
                db = self._connect(path)
                if db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION:
                    return db
            if db is not None:
                with contextlib.suppress(Exception):
                    db.close()
        if path.exists():
            reason = None
            db = None
            try:
                db = self._connect(path)
                ok = db.execute("PRAGMA integrity_check").fetchone()[0]
                ver = db.execute("PRAGMA user_version").fetchone()[0]
                if ok != "ok":
                    reason = f"integrity_check={ok!r}"
                elif ver != SCHEMA_VERSION:
                    reason = f"schema {ver} != {SCHEMA_VERSION}"
                else:
                    db.execute("INSERT INTO notes_fts(notes_fts) VALUES('integrity-check')")
                    rows = db.execute("SELECT (SELECT count(*) FROM notes), (SELECT count(*) FROM notes_fts)").fetchone()
                    if rows[0] != rows[1]:
                        reason = f"{rows[0]} notes but {rows[1]} search rows"
            except sqlite3.DatabaseError as e:
                code = (getattr(e, "sqlite_errorcode", None) or 0) & 0xFF
                if code in TRANSIENT_ERRORS and (code != sqlite3.SQLITE_CANTOPEN or self._files_usable(path)):
                    if db is not None:
                        with contextlib.suppress(Exception):
                            db.close()
                    raise
                reason = f"{type(e).__name__}: {e}"
            if reason is None:
                return db  # never writes here: tables added since are created by refresh
            if db is not None:
                with contextlib.suppress(Exception):
                    db.close()
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            for suffix in ("", "-wal", "-shm"):
                p = Path(str(path) + suffix)
                if os.path.lexists(p):
                    p.rename(Path(f"{path}{suffix}.bad-{stamp}"))
            self.recovered = f"index moved aside ({reason}); rebuilt from the notes"
        db = self._connect(path)
        db.executescript(SCHEMA_SQL)
        db.execute(INDEX_META_SQL)
        db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        db.execute("INSERT OR REPLACE INTO index_meta VALUES ('index_format', ?)", (str(INDEX_FORMAT),))
        return db

    def close(self) -> None:
        with self._mu:
            self.db.close()
        if self._lock_fd is not None:
            _unlock(self._lock_fd)
            self._lock_fd = None

    # --- indexing ---------------------------------------------------------------------------
    def refresh(self, force: bool = False, wipe: bool = False, extra: tuple[str, ...] = ()) -> dict:
        """Bring the index in line with the files. A file that cannot be read keeps its old row and adds a warning."""
        if not self.locked:
            return {}  # only the lock holder writes the index
        with self._mu:
            if not force and time.monotonic() - self._last_refresh < self.cfg.refresh_seconds:
                return {}
            namespaces, odd, complete, _ = self.cfg.namespace_scan()
            ns_warnings: list[tuple[str, str]] = [(GLOBAL, w) for w in odd]
            namespaces = sorted(set(namespaces) | set(extra))
            if not complete:  # keep namespaces we can no longer list, so their rows are not dropped
                namespaces = sorted(set(namespaces) | {r[0] for r in self.db.execute("SELECT DISTINCT ns FROM notes")})
            seen: set[str] = set()
            added = changed = 0
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.db.execute(INDEX_META_SQL)  # here, not at open: a failed write is a refresh warning, not a crash
                fmt = self.db.execute("SELECT value FROM index_meta WHERE key = 'index_format'").fetchone()
                reparse = fmt != (str(INDEX_FORMAT),)
                kept: list[int] = []  # rows kept without a re-read during a format change
                if wipe:  # same transaction as the reindex: a crash leaves the old index or the new one
                    self.db.execute("DELETE FROM notes")
                    self.db.execute("DELETE FROM notes_fts")
                known = {r[0]: (r[1:4], r[4], r[5]) for r in
                         self.db.execute("SELECT id, mtime_ns, ctime_ns, size, rowid, path FROM notes")}
                for ns in namespaces:
                    required = self.cfg.configured_sources(ns)
                    exclude = self.cfg.exclude(ns)
                    for src in self.cfg.sources(ns):
                        walk_errors: list[OSError] = []
                        for rel, p in iter_markdown(src, walk_errors, src in required, exclude):
                            nid = note_id(ns, src, rel)
                            if nid in seen:
                                continue
                            seen.add(nid)
                            old = known.get(nid)
                            try:
                                st = p.stat()
                                # ctime too: an edit that keeps size and restores mtime still changes ctime
                                same = old and old[0] == (st.st_mtime_ns, st.st_ctime_ns, st.st_size)
                                if same and not reparse:
                                    continue
                                self._index_file(ns, nid, p, st, old[1] if old else None)
                                if same:
                                    continue  # a format re-parse, not a change
                            except FileNotFoundError:
                                seen.discard(nid)  # deleted while we looked, or a dangling symlink
                                continue
                            except (OSError, UnicodeError) as e:
                                if old:
                                    kept.append(old[1])
                                ns_warnings.append((ns, _err(p, e if isinstance(e, OSError) else OSError(str(e)))))
                                continue
                            if old:
                                changed += 1
                            else:
                                added += 1
                        if any(not isinstance(e, SkippedName) for e in walk_errors):
                            # part of this source could not be listed: keep its rows rather than drop them
                            # (a skipped non-UTF-8 name was listed fine and never indexed, so it keeps nothing)
                            prefix = id_prefix(ns, src)
                            # an excluded row goes even so: the config, not the listing, decides it
                            unlisted = [k for k in known if k.startswith(prefix) and k not in seen
                                        and not exclude.match(k[len(prefix):], known[k][2])]
                            kept += [known[k][1] for k in unlisted]
                            seen.update(unlisted)
                        if walk_errors:
                            ns_warnings += [(ns, _err(Path(e.filename or src), e)) for e in walk_errors]
                gone = [nid for nid in known if nid not in seen]
                for nid in gone:
                    rowid = known[nid][1]
                    self.db.execute("DELETE FROM notes WHERE rowid=?", (rowid,))
                    self.db.execute("DELETE FROM notes_fts WHERE rowid=?", (rowid,))
                if reparse:
                    # kept rows still hold the old format: a ctime that never matches re-reads each once it is readable
                    self.db.executemany("UPDATE notes SET ctime_ns = -1 WHERE rowid = ?", [(r,) for r in kept])
                    self.db.execute("INSERT OR REPLACE INTO index_meta VALUES ('index_format', ?)", (str(INDEX_FORMAT),))
                self.db.execute("COMMIT")
            except BaseException:
                with contextlib.suppress(sqlite3.Error):  # SQLite may have rolled back already (disk full, I/O)
                    self.db.execute("ROLLBACK")
                raise
            self._last_refresh = time.monotonic()
            self.index_warnings = ns_warnings
            return {"added": added, "changed": changed, "removed": len(gone), "warnings": len(ns_warnings)}

    def _index_file(self, ns: str, nid: str, p: Path, st: os.stat_result, rowid: int | None) -> None:
        raw = p.read_bytes()  # any OSError happens here, before the index is touched
        n = notes.parse(raw.decode("utf-8", errors="replace"), p.stem)
        m = n.meta
        tags = ", ".join(notes.split_list(m.get("tags", "")))
        desc = notes.description(m)
        row = (nid, ns, str(p), p.stem, st.st_mtime_ns, st.st_ctime_ns, st.st_size, hashlib.sha256(raw).hexdigest(), n.title,
               desc, m.get("type"), m.get("owner"), m.get("date"), "\n".join(n.supersedes), tags)
        if rowid is not None:
            self.db.execute("DELETE FROM notes_fts WHERE rowid=?", (rowid,))
            self.db.execute(
                "UPDATE notes SET id=?, ns=?, path=?, stem=?, mtime_ns=?, ctime_ns=?, size=?, sha=?, title=?, description=?,"
                " type=?, owner=?, date=?, supersedes=?, tags=? WHERE rowid=?", (*row, rowid))
        else:
            rowid = self.db.execute(
                "INSERT INTO notes(id, ns, path, stem, mtime_ns, ctime_ns, size, sha, title, description, type, owner,"
                " date, supersedes, tags) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", row).lastrowid
        self.db.execute("INSERT INTO notes_fts(rowid, title, description, body, tags) VALUES (?,?,?,?,?)",
                        (rowid, n.title, desc or "", n.body, tags))

    def rebuild(self) -> dict:
        if not self.locked:
            return {}
        return self.refresh(force=True, wipe=True)

    def _safe_refresh(self, force: bool = False) -> dict:
        try:
            out = self.refresh(force)
        except Exception as e:  # serve the index as it stands rather than fail every read
            self.refresh_error = e
            self.index_warnings = [(GLOBAL, f"refresh failed: {type(e).__name__}")]
            return {"error": f"{type(e).__name__}: {e}"}
        self.refresh_error = None
        return out

    def scheduled_refresh(self, force: bool = False) -> dict:
        """The background tick: the same refresh a read does, so readers of index.db without a tool call stay current.
        Skipped while the index disk is below min_free_gb, like a write or a backup."""
        if not self.locked:
            return {}
        free = self.free_gb(self.cfg.data_dir)
        if free < self.cfg.min_free_gb:
            # no free-space figure: the loop logs a lasting problem once, and the figure moves every round
            return {"skipped": f"below min_free_gb ({self.cfg.min_free_gb} GB) at {self.cfg.data_dir}"}
        return self._safe_refresh(force)

    # --- reading ----------------------------------------------------------------------------
    @staticmethod
    def _in(namespaces: list[str]) -> str:
        return ",".join("?" * len(namespaces))

    def _hidden_rule(self, namespaces: list[str]):
        """Exact ids are superseded from any visible note; stems and titles only from a note in the same namespace."""
        by_id: dict[str, set[str]] = defaultdict(set)
        by_name: dict[tuple[str, str], set[str]] = defaultdict(set)
        q = f"SELECT id, ns, supersedes FROM notes WHERE supersedes != '' AND ns IN ({self._in(namespaces)})"
        for sid, sns, sup in self.db.execute(q, namespaces):
            for t in sup.split("\n"):
                if t:
                    by_id[t].add(sid)
                    by_name[(sns, t)].add(sid)

        def hidden(nid: str, ns: str, stem: str, title: str) -> bool:
            by = by_id.get(nid, set()) | by_name.get((ns, stem), set()) | by_name.get((ns, title), set())
            return bool(by - {nid})  # a note never hides itself

        return hidden

    def search(self, query: str, namespaces: list[str], limit: int = 10, type_: str | None = None,
               include_superseded: bool = False, with_modified: bool = False) -> list[dict]:
        self._safe_refresh()
        limit = max(1, min(int(limit), 50))
        with self._mu:
            hidden = (lambda *a: False) if include_superseded else self._hidden_rule(namespaces)
            for mode in ("and", "or"):
                q = fts_query(query, mode)
                if not q:
                    return []
                sql = (
                    "SELECT n.id, n.ns, n.title, n.type, n.date, n.stem, n.mtime_ns,"
                    " snippet(notes_fts, -1, '[', ']', ' ... ', 16), bm25(notes_fts, 5.0, 3.0, 1.0, 2.0)"
                    f" * (CASE WHEN n.description IS NULL THEN 1.0 ELSE {CURATED_BOOST} END) AS r"
                    " FROM notes_fts JOIN notes n ON n.rowid = notes_fts.rowid"
                    f" WHERE notes_fts MATCH ? AND n.ns IN ({self._in(namespaces)})"
                    + (" AND COALESCE(n.type, '') = ?" if type_ is not None else "") + " ORDER BY r LIMIT ?"
                )
                args = [q, *namespaces] + ([type_] if type_ is not None else []) + [limit * 3]
                hits = []
                for nid, ns, title, typ, date, stem, mtime_ns, snip, _ in self.db.execute(sql, args):
                    if hidden(nid, ns, stem, title):
                        continue
                    hit = {"id": nid, "namespace": ns, "title": title, "type": typ, "date": date, "snippet": snip}
                    if with_modified:
                        hit["modified"] = _iso_ns(mtime_ns)
                    hits.append(hit)
                    if len(hits) >= limit:
                        break
                if hits:
                    return hits
            return []

    def get(self, nid: str, namespaces: list[str], max_chars: int | None = None, with_modified: bool = False) -> dict:
        self._safe_refresh()
        with self._mu:
            row = self.db.execute(
                "SELECT ns, path, title, type, owner, date, supersedes, mtime_ns FROM notes WHERE id=? AND ns IN"
                f" ({self._in(namespaces)})", (nid, *namespaces)).fetchone()
        if not row:
            raise LookupError("note not found (unknown id, or not visible from this project)")
        ns, path, title, typ, owner, date, sup, mtime_ns = row
        if max_chars is None:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        else:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read(max_chars + 1)
        out = {"id": nid, "namespace": ns, "title": title, "type": typ, "owner": owner, "date": date,
               "supersedes": [s for s in sup.split("\n") if s], "text": text}
        if with_modified:
            out["modified"] = _iso_ns(mtime_ns)
        return out

    def recent(self, namespaces: list[str], limit: int = 10, type_: str | None = None,
               include_superseded: bool = True) -> list[dict]:
        items = self.list(namespaces, type_, min(max(1, int(limit)), 50), 0, include_superseded)["items"]
        return [{"id": i["id"], "namespace": i["namespace"], "title": i["title"], "type": i["type"] or None,
                 "date": i["date"]} for i in items]

    def list(self, namespaces: list[str], type_: str | None = None, limit: int = 50, offset: int = 0,
             include_superseded: bool = False) -> dict:
        self._safe_refresh()
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        with self._mu:
            hidden = (lambda *a: False) if include_superseded else self._hidden_rule(namespaces)
            sql = (f"SELECT id, ns, title, type, date, stem, mtime_ns FROM notes WHERE ns IN ({self._in(namespaces)})"
                   + (" AND COALESCE(type,'') = ?" if type_ is not None else "")
                   + " ORDER BY mtime_ns DESC, id")
            args = [*namespaces] + ([type_] if type_ is not None else [])
            items: list[dict] = []
            skip = offset
            cursor = self.db.execute(sql, args)
            try:
                for nid, ns, title, typ, date, stem, mtime_ns in cursor:  # one statement, so one read snapshot for the page
                    if hidden(nid, ns, stem, title):
                        continue
                    if skip:
                        skip -= 1
                        continue
                    items.append({"id": nid, "namespace": ns, "title": title, "type": typ or "", "date": date,
                                  "modified": _iso_ns(mtime_ns)})
                    if len(items) > limit:  # one extra visible row proves there is a next page
                        break
            finally:
                cursor.close()
        return {"items": items[:limit], "has_more": len(items) > limit}

    def counts(self, namespaces: list[str] | None = None) -> dict[str, int]:
        with self._mu:
            if namespaces is None:
                return dict(self.db.execute("SELECT ns, count(*) FROM notes GROUP BY ns"))
            return dict(self.db.execute(
                f"SELECT ns, count(*) FROM notes WHERE ns IN ({self._in(namespaces)}) GROUP BY ns", namespaces))

    def types(self, namespaces: list[str] | None = None) -> dict[str, int]:
        """Notes without a `type` in front matter have a NULL column; notes.py never defaults it to 'note'."""
        with self._mu:
            sql = "SELECT COALESCE(type, ''), count(*) FROM notes"
            if namespaces is not None:
                sql += f" WHERE ns IN ({self._in(namespaces)})"
            sql += " GROUP BY COALESCE(type, '')"
            return dict(self.db.execute(sql, namespaces or ()).fetchall())

    # --- writing ----------------------------------------------------------------------------
    @staticmethod
    def free_gb(p: Path) -> float:
        while not p.exists() and p != p.parent:
            p = p.parent
        return shutil.disk_usage(p).free / 1e9

    def disk_check(self, extra: list[Path] = ()) -> tuple[float, list[str]]:
        paths = list(self.cfg.disk_paths) or [self.cfg.data_dir, *([self.cfg.backup_dir] if self.cfg.backup_dir else [])]
        paths += list(extra)
        worst, warnings = float("inf"), []
        for p in paths:
            try:
                free = self.free_gb(p)
            except OSError as e:
                warnings.append(f"cannot check free space at {p}: {e.strerror or e}")
                continue
            worst = min(worst, free)
            if free < self.cfg.warn_free_gb:
                warnings.append(f"low disk space: {free:.1f} GB free at {p}")
        return worst, warnings

    def write(self, ns: str, title: str, body: str, meta: dict) -> dict:
        if not self.locked:
            raise LockedError("read-only store: writes go through the process that holds the writer lock")
        wd = self.cfg.write_dir(ns)
        # only the note's own disk is checked before saving: a hung or full backup disk must never block the save
        free = self.free_gb(wd)
        if free < self.cfg.min_free_gb:
            raise DiskFullError(f"refusing to write: {free:.1f} GB free at {wd}, minimum is {self.cfg.min_free_gb} GB")
        exclude = self.cfg.exclude(ns)

        def refuse(p: Path) -> None:  # a note the index skips would be lost silently
            glob = exclude.match_dir(None, wd) or exclude.match(p.name, p)
            if glob:
                raise ExcludedError(f"refusing to write {shown(p)}: exclude glob {glob!r} of project {ns!r} matches it,"
                                    " so it would never be indexed; change the title, the write_dir or the exclude list")

        meta = {k: v for k, v in meta.items() if v}
        meta.setdefault("date", dt.date.today().isoformat())
        path = notes.create_new(wd, title, notes.render(title, body, meta), root=self.cfg.configured_write_dir(ns),
                                check=refuse)
        _, warnings = self.disk_check([wd])
        nid = note_id(ns, wd, path.name)
        backup = None
        if self.cfg.backup_dir:
            problem = backup_root_problem(self.cfg)
            if problem:
                warnings.append(f"note saved, but not copied to backup: {problem}")
            else:
                try:
                    dst = backup_path(self.cfg, ns, wd, path.name)
                    notes.copy_durable(path, dst, root=self.cfg.backup_dir)
                    backup = str(dst)
                except OSError as e:
                    warnings.append(f"note saved, but the backup copy failed: {e}")
        try:
            self.refresh(force=True, extra=(ns,))  # indexed even when the notes folder cannot be listed
            warnings += [w for n, w in self.index_warnings if n == ns]
        except Exception as e:
            self._last_refresh = 0.0
            self.refresh_error = e
            warnings.append(f"note saved; index update failed ({type(e).__name__}: {e}), retried on the next read")
        return {"id": nid, "path": str(path), "backup": backup, "warnings": warnings}

    # --- backup, restore drill ----------------------------------------------------------------
    def backup(self, started: float | None = None) -> dict:
        """Mirror every source note to backup_dir/notes (never deletes) and snapshot the index.

        started: when the caller, holding the writer lock, began a refresh that succeeded just before this read-only
        backup. Its snapshot is then as complete as the lock holder's, and the drill checks it as strictly."""
        problem = backup_root_problem(self.cfg)
        if problem:
            raise RuntimeError(problem)
        from_reader = not self.locked and started is None
        if started is None:
            started = fs_now(self.cfg.data_dir)  # before the refresh: a note created during it counts as pending
        if self.locked:
            self._safe_refresh(force=True)  # the snapshot should hold every note the mirror copies
        _, warnings = self.disk_check()
        free = min(self.free_gb(self.cfg.backup_dir), self.free_gb(self.cfg.data_dir))
        if free < self.cfg.min_free_gb:
            raise DiskFullError(f"refusing to back up: {free:.1f} GB free; " + "; ".join(warnings))
        namespaces, odd, complete, stranded = self.cfg.namespace_scan(find_stranded=True)
        warnings += odd
        root = self.cfg.backup_dir
        failed: list[str] = [f"{s}: notes outside a namespace folder, not backed up" for s in stranded]
        if not complete:
            failed.append(f"{self.cfg.data_dir / 'notes'}: cannot be listed; notes of unlisted projects may be missing")
            with self._mu:
                namespaces = sorted(set(namespaces) | {r[0] for r in self.db.execute("SELECT DISTINCT ns FROM notes")})
        copied = 0
        manifest: dict[str, dict] = {}
        for ns in namespaces:
            required = self.cfg.configured_sources(ns)
            for src in self.cfg.sources(ns):
                manifest[f"{safe_name(ns)}/{source_key(src)}"] = {
                    "namespace": ns, "source": str(src), "kind": "file" if src.suffix == ".md" else "folder"}
                walk_errors: list[OSError] = []
                for rel, p in iter_markdown(src, walk_errors, src in required):  # excluded files too: never lost
                    dst = backup_path(self.cfg, ns, src, rel)
                    try:
                        if dst.exists() and dst.stat().st_size == p.stat().st_size and _sha(dst) == _sha(p):
                            continue
                        notes.copy_durable(p, dst, root=root)
                        copied += 1
                    except FileNotFoundError as e:
                        if not os.path.lexists(p):
                            continue  # deleted while we copied
                        if os.path.islink(p) and not os.path.exists(p):
                            warnings.append(f"{shown(p)}: dangling symlink, skipped")
                        else:
                            failed.append(_err(p, e))  # the backup side vanished (unmounted, temp file swept)
                    except OSError as e:
                        failed.append(_err(p, e))
                failed += [_err(Path(e.filename or src), e) for e in walk_errors]
        old_manifest = root / "notes" / "MANIFEST.json"
        with contextlib.suppress(OSError, ValueError):
            manifest = {**json.loads(old_manifest.read_text(encoding="utf-8")), **manifest}  # keep removed sources
        mtmp = notes._durable_tmp(root / "notes", json.dumps(manifest, indent=1, sort_keys=True).encode(), root=root)
        os.replace(mtmp, root / "notes" / "MANIFEST.json")

        snaps = root / "snapshots"
        snaps.mkdir(exist_ok=True)
        # UTC with microseconds and pid: ordered across DST changes, and two backups never share a name
        snap = snaps / f"index-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{os.getpid()}.db"
        fd, local = tempfile.mkstemp(dir=self.cfg.data_dir, prefix=".snapshot-", suffix=".db")
        os.close(fd)
        try:
            with self._mu, contextlib.closing(sqlite3.connect(local)) as out:
                self.db.backup(out)  # to local disk, so the lock is held only briefly
            with contextlib.closing(sqlite3.connect(local)) as out:
                out.execute("PRAGMA journal_mode=DELETE")  # one self-contained file, no -wal beside it
                out.execute("CREATE TABLE backup_meta(started REAL NOT NULL, from_reader INTEGER NOT NULL)")
                out.execute("INSERT INTO backup_meta VALUES (?, ?)", (started, int(from_reader)))
                out.commit()
            notes.copy_durable(Path(local), snap, root=root)  # the slow copy to the backup disk, outside the lock
        finally:
            Path(local).unlink(missing_ok=True)
        now = time.time()
        cutoff = now - self.cfg.snapshot_keep_days * 86400
        pruned = 0
        for old in snaps.glob("index-*.db"):
            with contextlib.suppress(FileNotFoundError):  # another backup may prune it first
                if old != snap and old.stat().st_mtime < cutoff:
                    old.unlink()
                    pruned += 1
        tmp_glob = f"{notes.TMP_PREFIX}*.tmp"
        for left in [*snaps.glob(tmp_glob), *(root / "notes").rglob(tmp_glob)]:
            with contextlib.suppress(FileNotFoundError):  # a copy in flight renames its temp file away
                if left.stat().st_ctime < now - 86400:  # from a backup that died mid-copy; ctime, as mtime is backdated
                    left.unlink()
        return {"ok": not failed, "copied": copied, "snapshot": str(snap), "pruned": pruned,
                "failed": failed, "warnings": warnings}

    def health(self, namespaces: list[str] | None = None) -> dict:
        """Last backup, last drill and backup placement. With namespaces, warnings are limited to those."""
        stamp = self.cfg.data_dir / "backup.stamp"
        log = self.cfg.data_dir / "drill.log"
        last = log.read_text(encoding="utf-8").splitlines()[-1:] if log.exists() else []
        problems = []
        if self.cfg.backup_dir:
            p = backup_root_problem(self.cfg)
            if p:
                problems.append(p)
            else:
                with contextlib.suppress(OSError):
                    if os.stat(self.cfg.backup_dir).st_dev == os.stat(self.cfg.data_dir).st_dev:
                        problems.append("backup_dir is on the same filesystem as data_dir: it does not survive losing it")
        return {"backup_dir": str(self.cfg.backup_dir) if self.cfg.backup_dir else None,
                "backup_problems": problems,
                "last_backup_hours_ago": round((time.time() - stamp.stat().st_mtime) / 3600, 1)
                if stamp.exists() else None,
                # details stay in drill.log; a scoped caller gets no machine-wide counts or paths
                "last_drill": " ".join(last[0].split()[:2 if namespaces is not None else 4]) if last else None,
                "index_warnings": [w for ns, w in self.index_warnings
                                   if namespaces is None or ns in namespaces][:20]}

    def maybe_backup(self, every_hours: float, started: float | None = None) -> dict | None:
        """Backup + drill when the last one is older than every_hours (catches up after sleep or downtime).
        started: as for backup."""
        stamp = self.cfg.data_dir / "backup.stamp"
        if not self.cfg.backup_dir or every_hours <= 0:
            return None
        retry = self.cfg.data_dir / "backup.retry"
        now = time.time()
        if stamp.exists() and now - stamp.stat().st_mtime < every_hours * 3600:
            return None
        if retry.exists() and now - retry.stat().st_mtime < min(3600, every_hours * 3600):
            return None  # a failed run retries hourly, not every check
        retry.touch()
        out = {"backup": self.backup(started), "drill": drill(self.cfg)}
        if out["backup"]["ok"] and out["drill"]["ok"]:
            stamp.touch()
            retry.unlink(missing_ok=True)
        return out


def drill(cfg: Config) -> dict:
    """Prove a restore works without touching the live index: the latest snapshot opens clean, and every note has
    an identical backup copy. Notes created or edited after that backup started are pending, not failures."""
    problem = backup_root_problem(cfg)
    if problem:
        raise RuntimeError(problem)
    problems: list[str] = []
    snaps = []
    for f in (cfg.backup_dir / "snapshots").glob("index-*.db"):
        with contextlib.suppress(FileNotFoundError):  # pruned while we looked
            snaps.append((f.stat().st_mtime, f.name, f))
    snaps = [f for *_, f in sorted(snaps)]  # newest by write time, not by name (clock steps, old name format)
    snap_rows = None
    snap_ids: set[str] | None = None
    snap_ns: set[str] = set()
    from_reader = 0
    notices: list[str] = []
    started = float("inf")  # no recorded start: nothing counts as pending
    if not snaps:
        problems.append("no index snapshot")
    else:
        with tempfile.TemporaryDirectory() as td:
            t = Path(td) / "restore.db"
            try:
                shutil.copyfile(snaps[-1], t)
                with contextlib.closing(sqlite3.connect(t)) as db:
                    ok = db.execute("PRAGMA integrity_check").fetchone()[0]
                    if ok != "ok":
                        problems.append(f"snapshot {snaps[-1].name}: integrity_check={ok}")
                    else:
                        db.execute("INSERT INTO notes_fts(notes_fts) VALUES('integrity-check')")
                        snap_rows = db.execute("SELECT count(*) FROM notes").fetchone()[0]
                        snap_ids = {r[0] for r in db.execute("SELECT id FROM notes")}
                        snap_ns = {r[0] for r in db.execute("SELECT DISTINCT ns FROM notes")}
                        with contextlib.suppress(sqlite3.Error):
                            started, from_reader = db.execute("SELECT started, from_reader FROM backup_meta").fetchone()
            except (sqlite3.DatabaseError, OSError) as e:
                problems.append(f"snapshot {snaps[-1].name}: {e}")
    if started == float("inf"):
        snap_ids = None  # without the start time we cannot tell old notes from new ones
    checked = missing = differ = pending = not_in_snap = 0
    unreadable: list[str] = []
    namespaces, _, complete, stranded = cfg.namespace_scan(find_stranded=True)
    if not complete:
        problems.append(f"{cfg.data_dir / 'notes'} cannot be listed; checked the namespaces the snapshot knows")
        namespaces = sorted(set(namespaces) | snap_ns)
    if stranded:
        problems.append(f"{len(stranded)} files or folders outside the namespace folders hold notes nothing indexes or backs up: "
                        + "; ".join(stranded[:5]))
    for ns in namespaces:
        required = cfg.configured_sources(ns)
        exclude = cfg.exclude(ns)
        for src in cfg.sources(ns):
            walk_errors: list[OSError] = []
            for rel, p in iter_markdown(src, walk_errors, src in required):  # excluded files are backed up too
                dst = backup_path(cfg, ns, src, rel)
                try:
                    st = p.stat()
                    edited_since = st.st_mtime >= started
                    # ctime also catches a note copied in with an old mtime; only used for the snapshot check, since a
                    # restore sets every ctime to now and would otherwise hide a rotten backup copy as "pending"
                    newer_than_snapshot = max(st.st_mtime, st.st_ctime) >= started
                    has_copy = dst.exists()
                    same = has_copy and _sha(dst) == _sha(p)
                except FileNotFoundError:
                    continue  # deleted while we looked, or a dangling symlink
                except OSError as e:
                    unreadable.append(_err(p, e))
                    continue
                checked += 1
                if (snap_ids is not None and not newer_than_snapshot and note_id(ns, src, rel) not in snap_ids
                        and not exclude.match(rel, p)):  # never indexed, so never in a snapshot
                    not_in_snap += 1
                if same:
                    continue
                if edited_since:
                    pending += 1
                elif not has_copy:
                    # copied in after the backup started (cp -p, rsync -a keep an old mtime): ctime tells
                    if newer_than_snapshot:
                        pending += 1
                    else:
                        missing += 1
                else:
                    differ += 1
            unreadable += [_err(Path(e.filename or src), e) for e in walk_errors]
    if not_in_snap:
        msg = _plural(not_in_snap, "note that existed when the backup started is",
                      "notes that existed when the backup started are") + " not in the snapshot"
        # a backup taken beside the server snapshots its index as last refreshed; the notes themselves are checked
        (notices if from_reader else problems).append(msg)
    if missing:
        problems.append(_plural(missing, "note has", "notes have") + " no backup copy")
    if differ:
        problems.append(_plural(differ, "backup copy differs", "backup copies differ") + " from notes not edited since the backup")
    if unreadable:
        problems.append(_plural(len(unreadable), "note or folder", "notes or folders") + " unreadable: "
                        + "; ".join(unreadable[:5]))
    result = {"ok": not problems, "checked": checked, "pending": pending, "notices": notices,
              "snapshot": snaps[-1].name if snaps else None, "snapshot_notes": snap_rows, "problems": problems,
              "at": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
    cfg.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(cfg.data_dir / "drill.log", "a", encoding="utf-8", errors="backslashreplace") as f:
        f.write(f"{result['at']} {'PASS' if result['ok'] else 'FAIL'} checked={checked} pending={pending} "
                f"snapshot_notes={snap_rows} {' '.join('; '.join(problems).split())}\n")  # always one line
    return result
