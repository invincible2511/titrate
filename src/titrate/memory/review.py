"""`titrate memory review`: which notes earn their place, and whether recall does. Read only.

It measures and suggests; the user, or their AI tool when asked, decides by writing a new note that supersedes
another. Nothing here changes, hides or deletes a note. No model calls: similarity is plain word overlap.
"""

from __future__ import annotations

import datetime as dt
import re
import sqlite3
import time
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from ..hooks import MEMORY_NOTICE, memory_line
from ..router import printable
from . import usage
from .query import STOP, honours_id
from .settings import GLOBAL
from .usage import DAY

LEDGER_DAYS = 30
NOISE_POINTERS = 3       # pointed to this often and never opened: the title draws recall, the note is not wanted
SIMILAR_TITLES = 0.6     # share of title words in common (Jaccard)...
TITLE_SHARED = 2         # ...with at least this many shared, numbers left out, so daily logs never pair by date
SIMILAR_TEXT = 0.6       # share of distinct words in common across title, description, tags and body...
MIN_TEXT_WORDS = 10      # ...for notes with at least this many; shorter ones overlap by chance
# 0.6 of at least 10 words is at least 6 shared words; asking 4 of them to be rare leaves room for common ones while
# only pairs that share that much are ever compared, which keeps thousands of notes quick
TEXT_SHARED = 4
TEXT_LIMIT = 20          # items per section in the text report; --json lists all
OFF_POINTERS = 20        # with at least this many pointers in LEDGER_DAYS...
OFF_SHARE = 0.05         # ...and at most this share opened, recall clearly costs more than it gives
SAMPLE = ("Pin Kafka clients to 3.7", "2026-01-01")   # doctor.MEMORY_SAMPLE's title and date, so both agree
CHARS_PER_TOKEN = 4      # as doctor


def _tokens(text: str) -> int:
    return -(-len(text) // CHARS_PER_TOKEN)


def _words(text: str, min_len: int = 1) -> set[str]:
    return {w for w in re.findall(r"[^\W_]+", (text or "").casefold())
            if len(w) >= min_len and w not in STOP and not w.isnumeric()}


def _rare_limit(n: int) -> int:
    """A word in more notes of a namespace than this pairs nothing: every note in a small one, few in a large one."""
    return max(10, 2000 // max(n, 1))


def _day(t: float | None) -> str | None:
    return dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).date().isoformat() if t else None


class Snapshot:
    """usage.db and the pointers not harvested yet: since (None: not measured yet), per-id counts and last times by
    usage.KINDS, the (id, time) pointer events, and a problem in reading them."""

    def __init__(self, since: float | None = None, notes: dict | None = None, pointers: set | None = None,
                 problem: str | None = None) -> None:
        self.since, self.notes, self.pointers, self.problem = since, notes or {}, pointers or set(), problem


def snapshot(cfg, cache: Path, now: float | None = None) -> Snapshot:
    """Read only, never raises: a problem is in .problem."""
    snap = Snapshot()
    keys = [*usage.KINDS, *(f"last_{k}" for k in usage.KINDS)]

    def work(db: sqlite3.Connection):
        row = db.execute("SELECT value FROM meta WHERE key = 'since'").fetchone()
        rows = db.execute("SELECT id, pointed, searched, opened, last_pointed, last_searched, last_opened FROM usage")
        return (row[0] if row else None, {nid: dict(zip(keys, v)) for nid, *v in rows},
                set(db.execute("SELECT id, at FROM pointers")))

    for _ in range(2):
        try:
            got = usage.read(usage.path(cfg), work)
        except usage.Changed:
            snap.problem = "usage data changed while it was read; run it again"
            continue
        except Exception as e:
            snap.problem = f"usage data unreadable ({type(e).__name__}: {e})"
            break
        snap.problem = None
        if got:
            snap.since, snap.notes, snap.pointers = got
        break
    horizon = (now or time.time()) - usage.KEEP_DAYS * DAY
    for nid, at in usage.seen_pointers(cache):
        if at >= horizon and (nid, at) not in snap.pointers:
            snap.pointers.add((nid, at))
            n = snap.notes.setdefault(nid, {**dict.fromkeys(usage.KINDS, 0), **dict.fromkeys(keys[3:])})
            n["pointed"] += 1
            n["last_pointed"] = max(n["last_pointed"] or 0, at)
    return snap


def read_notes(db: sqlite3.Connection) -> list[dict]:
    rows = db.execute("SELECT n.id, n.ns, n.stem, n.title, n.description, n.tags, n.supersedes, n.mtime_ns, f.body"
                      " FROM notes n JOIN notes_fts f ON f.rowid = n.rowid ORDER BY n.ns, n.id")
    keys = ("id", "ns", "stem", "title", "description", "tags", "supersedes", "mtime_ns", "body")
    return [dict(zip(keys, r)) for r in rows]


def _replaced_by(notes: list[dict]) -> dict[str, list[str]]:
    """old id -> ids of the notes that supersede it, matched as query.hidden_rule does: an exact id from a note in any
    namespace, a stem or title only from a note in the same one."""
    by_id = {n["id"] for n in notes}
    by_name: dict[tuple[str, str], list[str]] = defaultdict(list)
    for n in notes:
        for name in {n["stem"], n["title"]} - {None, ""}:
            by_name[(n["ns"], name)].append(n["id"])
    out: dict[str, list[str]] = defaultdict(list)
    for n in notes:
        for t in filter(None, (n["supersedes"] or "").split("\n")):
            for old in ([t] if t in by_id and honours_id(n["ns"], t) else []) + by_name.get((n["ns"], t), []):
                if old != n["id"] and n["id"] not in out[old]:
                    out[old].append(n["id"])
    return out


def _pairs(sets: list[set[str]], need: int) -> set[tuple[int, int]]:
    """Index pairs sharing at least `need` rare words, counted over the word lists; no other pair is looked at."""
    postings: dict[str, list[int]] = defaultdict(list)
    for i, ws in enumerate(sets):
        for w in ws:
            postings[w].append(i)
    limit = _rare_limit(len(sets))
    shared: Counter = Counter()
    for ids in postings.values():
        if 1 < len(ids) <= limit:
            shared.update(combinations(ids, 2))
    return {p for p, k in shared.items() if k >= need}


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


def _similar(current: list[dict]) -> list[dict]:
    """Pairs in one namespace with very similar titles or much the same words, neither superseding the other."""
    found = []
    by_ns: dict[str, list[dict]] = defaultdict(list)
    for n in current:
        by_ns[n["ns"]].append(n)
    for group in by_ns.values():
        titles = [_words(n["title"] or n["stem"]) for n in group]
        texts = [_words(" ".join(filter(None, (n["title"], n["description"], n["tags"], n["body"]))), 3)
                 for n in group]
        for i, j in sorted(_pairs(titles, TITLE_SHARED) | _pairs(texts, TEXT_SHARED)):
            t = _jaccard(titles[i], titles[j]) if len(titles[i] & titles[j]) >= TITLE_SHARED else 0.0
            x = _jaccard(texts[i], texts[j]) if min(len(texts[i]), len(texts[j])) >= MIN_TEXT_WORDS else 0.0
            if t >= SIMILAR_TITLES or x >= SIMILAR_TEXT:
                older, newer = sorted((group[i], group[j]), key=lambda n: (n["mtime_ns"] or 0, n["id"]))
                found.append({
                    "namespace": older["ns"], "ids": [older["id"], newer["id"]],
                    "titles": [older["title"], newer["title"]], "title_overlap": round(t, 2),
                    "word_overlap": round(x, 2),
                    "suggestion": "Possible duplicate or contradiction: read both. If one replaces the other, write a"
                                  f" new note with supersedes: {older['id']} (or both ids, to merge them)."})
    return found


def _chains(notes: list[dict], replaced_by: dict[str, list[str]], hidden: set[str]) -> list[dict]:
    """Each note that replaces others and is itself still shown, with everything it replaces, newest first. A note
    superseded only from another project's namespace is hidden only where that namespace is visible too."""
    by_id = {n["id"]: n for n in notes}
    replaces: dict[str, list[str]] = defaultdict(list)
    for old, news in replaced_by.items():
        for new in news:
            replaces[new].append(old)
    out = []
    for head in sorted(replaces):
        if head in hidden:
            continue   # listed under the note that replaces it
        seen, order, todo = {head}, [], [(old, head) for old in replaces[head]]
        while todo:
            nid, by = todo.pop(0)
            if nid not in seen:
                seen.add(nid)
                old, new = by_id[nid], by_id[by]
                entry = {"id": nid, "namespace": old["ns"], "title": old["title"]}
                if nid not in hidden:
                    entry["superseded_from"] = new["ns"]
                order.append(entry)
                todo += [(o, nid) for o in replaces.get(nid, [])]
        out.append({"id": head, "namespace": by_id[head]["ns"], "title": by_id[head]["title"], "replaces": order,
                    "suggestion": "For context: search leaves the replaced notes out unless asked; they stay on disk."})
    return out


def ledger(cfg, snap: Snapshot, now: float | None = None) -> dict:
    """Recall's cost and payoff over LEDGER_DAYS: pointers shown, their estimated tokens (each pointer costs what
    doctor shows per note, plus one notice per prompt), and how many pointers' notes were opened afterwards."""
    now = now or time.time()
    shown = [(nid, at) for nid, at in snap.pointers if at >= now - LEDGER_DAYS * DAY]
    prompts = len({at for _, at in shown})   # the hook stamps every pointer of one answer with the same time
    tokens = sum(_tokens(memory_line(nid, *SAMPLE)) for nid, _ in shown)
    tokens += prompts * _tokens(MEMORY_NOTICE)
    opened = sum(1 for nid, at in shown if (snap.notes.get(nid, {}).get("last_opened") or 0) > at)
    out = {"days": LEDGER_DAYS, "pointers": len(shown), "prompts": prompts, "tokens": tokens, "opened": opened}
    if cfg.recall and len(shown) >= OFF_POINTERS and opened <= len(shown) * OFF_SHARE:
        out["suggestion"] = "titrate memory recall off"
    return out


def review(cfg, notes: list[dict], snap: Snapshot, days: int, now: float | None = None) -> dict:
    now = now or time.time()
    cutoff = now - days * DAY
    replaced_by = _replaced_by(notes)
    ns_of = {n["id"]: n["ns"] for n in notes}
    # hidden wherever it shows: superseded from its own namespace or from global, which is visible wherever it is
    hidden = {old for old, news in replaced_by.items() if any(ns_of[s] in (ns_of[old], GLOBAL) for s in news)}
    current = [n for n in notes if n["id"] not in hidden]
    use = snap.notes

    def item(n: dict, suggestion: str) -> dict:
        u = use.get(n["id"], {})
        return {"id": n["id"], "namespace": n["ns"], "title": n["title"], "pointed": u.get("pointed", 0),
                "searched": u.get("searched", 0), "opened": u.get("opened", 0),
                "last_opened": _day(u.get("last_opened")), "suggestion": suggestion}

    noise = [item(n, f"Recall pointed to it {use[n['id']]['pointed']} times and it was never opened. Give it a"
                     " clearer title or a description with its key words, or write a new note with"
                     f" supersedes: {n['id']} to replace it.")
             for n in current if use.get(n["id"], {}).get("pointed", 0) >= NOISE_POINTERS
             and not use[n["id"]].get("opened")]
    noisy = {i["id"] for i in noise}
    measured = snap.since is not None and snap.since <= cutoff
    unused = [item(n, f"Not opened in {days} days. Keep it if it still holds; if it is outdated, write a new note"
                      f" with supersedes: {n['id']} to replace it.")
              for n in current if measured and n["id"] not in noisy and (n["mtime_ns"] or 0) / 1e9 < cutoff
              and (use.get(n["id"], {}).get("last_opened") or 0) < cutoff]
    for items in (noise, unused):   # the ones most often in front of the AI first
        items.sort(key=lambda i: (-i["pointed"], -i["searched"], i["id"]))
    out = {"days": days, "measured_since": _day(snap.since), "fade_days": cfg.fade_days, "recall_noise": noise,
           "unused": unused, "similar": _similar(current), "superseded": _chains(notes, replaced_by, hidden),
           "ledger": ledger(cfg, snap, now), "warnings": [snap.problem] if snap.problem else []}
    if not measured:
        out["warnings"].append(
            "usage is measured while `titrate mcp` runs, " + (f"since {_day(snap.since)}" if snap.since else
                                                              "and it has not run with memory on yet")
            + f"; unused notes are listed once it has measured {days} days")
    return out


def ledger_line(led: dict) -> str:
    line = (f"recall in the last {led['days']} days: {led['pointers']:,} pointer{'s' * (led['pointers'] != 1)}"
            f" (~{led['tokens']:,} tokens), {led['opened']:,} later opened")
    if led.get("suggestion"):
        line += f"; it does not earn its place, turn it off with: {led['suggestion']}"
    return line


def _replaced(o: dict) -> str:
    where = f" (superseded from {o['superseded_from']}, so hidden only where its notes show)" \
        if "superseded_from" in o else ""
    return f"    replaces {o['id']}: {o['title']}{where}"


def render(r: dict) -> str:
    lines = [f"Memory review (read only; nothing is changed). Usage measured since {r['measured_since'] or 'not yet'}."]

    def section(title: str, items: list[dict], show) -> None:
        lines.extend(["", f"{title}: {len(items) or 'none'}"])
        for i in items[:TEXT_LIMIT]:
            lines.extend(show(i))
        if len(items) > TEXT_LIMIT:
            lines.append(f"  and {len(items) - TEXT_LIMIT:,} more (titrate memory review --json lists all)")

    section("Pointed to often, never opened", r["recall_noise"],
            lambda i: [f"  {i['id']}: {i['title']}", f"    {i['suggestion']}"])
    section(f"Not opened in {r['days']} days", r["unused"],
            lambda i: [f"  {i['id']}: {i['title']}", f"    {i['suggestion']}"])
    section("Possible duplicates or contradictions", r["similar"],
            lambda i: [f"  {i['ids'][0]}: {i['titles'][0]}", f"  {i['ids'][1]}: {i['titles'][1]}",
                       f"    {i['suggestion']}"])
    section("Superseded, for context", r["superseded"],
            lambda i: [f"  {i['id']}: {i['title']}"] + [_replaced(o) for o in i["replaces"]])
    lines += ["", ledger_line(r["ledger"])[:1].upper() + ledger_line(r["ledger"])[1:]]
    if r["fade_days"]:
        lines.append(f"Notes unchanged for {r['fade_days']} days and never opened rank a little lower in search and"
                     " recall.")
    lines += [f"Note: {w}" for w in r["warnings"]]
    return printable("\n".join(lines))   # a title may hold escape codes
