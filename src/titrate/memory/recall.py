"""Notes that clearly match a prompt, for the Claude Code hook: id, title and date only, never a note's text.

Read only and quick: index.db is opened read only (with no writer running, as immutable, since a plain read-only open
of a WAL database leaves -wal and -shm files behind), never the writer lock, a refresh or a write; a query still
running at the deadline is interrupted. usage.db, for fading, is read the same way. Kept apart from store.py so the
hook imports little.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import sqlite3
import time
import unicodedata

from . import namespaces as nsmod
from .query import STOP, hidden_rule, in_list, query_words
from .settings import load
from .usage import fade_rule

CANDIDATES = 50
MAX_TERMS = 32
MAX_PROMPT = 4000
TITLE_CHARS = 80
MAX_ID = 200
RARE_SHARE = 0.10   # a word in more than this share of all notes cannot make a match on its own
# Prompt filler, negations, ordering words and everyday coding words: they would match many titles without saying
# what the prompt is about. Search keeps them; recall must be sure.
FILLER = frozenset(
    "about add added after again all also any before bug bugs build builds can't change changes code does don't done"
    " each error errors file files fix fixed fixing from get going got help into issue issues just know let lets like"
    " look make more most much need new not now okay one only please really run running see some something still"
    " sure test tests than then thing things think try update updates use using very want way when where will with"
    " work working works yes".split())


def terms(prompt: str) -> list[str]:
    """The prompt's distinct topic words: no stop words, filler, numbers or words under three letters."""
    out: dict[str, str] = {}
    for w in query_words(prompt[:MAX_PROMPT]):
        low = w.lower()
        if len(w) < 3 or "'" in w or "\u2019" in w or "\u2018" in w or low in STOP or low in FILLER or w.isdigit():
            continue
        out.setdefault(_norm(w), w)
    return list(out.values())[:MAX_TERMS]


def _norm(text: str) -> str:
    """Compare as unicode61 tokens do: case and accents folded, any other separator one space."""
    folded = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", folded.casefold()))


def needed(n: int) -> int:
    """Distinct prompt words a note's title, description or tags must hold. A long prompt matches more by chance."""
    return 2 if n <= 6 else 3


def _state(path) -> tuple:
    def one(p):
        try:
            st = os.stat(p)
            return st.st_size, st.st_mtime_ns
        except FileNotFoundError:
            return None

    return one(path), one(f"{path}-wal")


def _open(path, immutable: bool, deadline: float) -> sqlite3.Connection:
    ro = "mode=ro&immutable=1" if immutable else "mode=ro"
    db = sqlite3.connect(f"{path.as_uri()}?{ro}", uri=True, isolation_level=None, check_same_thread=False,
                         timeout=max(0.0, deadline - time.monotonic()))
    db.set_progress_handler(lambda: time.monotonic() > deadline, 100)  # true interrupts the query
    return db


def _rare(db: sqlite3.Connection, words: list[str]) -> set[str]:
    """The words (normalized) found in at most RARE_SHARE of all notes, at least one note's worth."""
    limit = max(1, int(db.execute("SELECT count(*) FROM notes").fetchone()[0] * RARE_SHARE))
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.recall_vocab USING fts5vocab(main, notes_fts, 'row')")
    docs: dict[str, int] = {}
    rare = set()
    for word in map(_norm, words):
        for token in word.split():
            if token not in docs:
                row = db.execute("SELECT doc FROM temp.recall_vocab WHERE term = ?", (token,)).fetchone()
                # A word the index spells differently (it only lowercases) is found nowhere; never call it rare.
                docs[token] = row[0] if row else limit + 1
        if word and min(docs[t] for t in word.split()) <= limit:
            rare.add(word)
    return rare


def _one_line(text: str, limit: int) -> str:
    text = "".join(c for c in " ".join((text or "").split()) if c.isprintable()).rstrip(".")
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def _date(date: str | None, mtime_ns: int | None) -> str:
    if date and re.match(r"\d{4}-\d{2}-\d{2}", date):
        return date[:10]
    if mtime_ns:
        return dt.datetime.fromtimestamp(mtime_ns / 1e9, tz=dt.timezone.utc).date().isoformat()
    return ""


def find(settings: dict, folder: str, prompt: str, deadline: float, limit: int = 10) -> list[tuple[str, str, str]]:
    """(id, title, date) of the best matching notes in the folder's project and global, best first. Raises on any
    problem; the hook drops the pointers then."""
    cfg = load(settings)
    words = terms(prompt)
    if not (cfg.enabled and cfg.recall) or len(words) < 2 or not cfg.db_path.is_file():
        return []
    d = nsmod.project_dir(folder)
    visible = nsmod.visible(cfg, d, key=nsmod.local_key(d) or nsmod.project_key(d))
    match = "{title description tags} : (" + " OR ".join(f'"{w}"' for w in words) + ")"
    # fading only reorders notes that match as many prompt words, since those come first below
    fade = fade_rule(cfg, timeout=deadline - time.monotonic())
    sql = ("SELECT n.id, n.ns, n.stem, n.title, n.date, n.mtime_ns, highlight(notes_fts, 0, char(1), char(2)),"
           " highlight(notes_fts, 1, char(1), char(2)), highlight(notes_fts, 3, char(1), char(2))"
           " FROM notes_fts JOIN notes n ON n.rowid = notes_fts.rowid"
           f" WHERE notes_fts MATCH ? AND n.ns IN ({in_list(visible)})"
           " ORDER BY bm25(notes_fts, 5.0, 3.0, 1.0, 2.0)" + (" * titrate_fade(n.id, n.mtime_ns)" if fade else "")
           + " LIMIT ?")
    need = needed(len(words))
    before = _state(cfg.db_path)
    immutable = before[1] is None   # no -wal file: no writer has the index open
    db = _open(cfg.db_path, immutable, deadline)
    try:
        if fade:
            db.create_function("titrate_fade", 2, fade, deterministic=True)
        rare = _rare(db, words)
        if not rare:
            return []
        found = []
        for rank, (nid, ns, stem, title, date, mtime_ns, *marked) in enumerate(
                db.execute(sql, [match, *visible, CANDIDATES])):
            hits = {_norm(m) for text in marked if text for m in re.findall("\x01(.*?)\x02", text, re.S)}
            if len(hits) >= need and hits & rare and len(nid) <= MAX_ID and nid.isprintable():
                found.append((-len(hits), rank, nid, ns, stem, title, date, mtime_ns))
        if not found:
            return []
        hidden = hidden_rule(db, visible)
    finally:
        db.close()
    if immutable and _state(cfg.db_path) != before:
        return []   # a writer opened the index while it was read as unchanging, so the read may be torn
    return [(nid, _one_line(title or stem, TITLE_CHARS), _date(date, mtime_ns))
            for *_, nid, ns, stem, title, date, mtime_ns in sorted(found)
            if not hidden(nid, ns, stem, title)][:limit]
