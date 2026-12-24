"""Search query parsing and the superseded-note rule, shared by the store and the recall hook. Imports nothing heavy."""

from __future__ import annotations

import re
from collections import defaultdict

from .settings import safe_name

CONTRACTION_ENDINGS = frozenset({"s", "re", "ve", "ll", "d", "m"})

# Filler words in symptom-style questions match almost every note and drown the real terms. Negations, ordering
# words, SQL/tech keywords and short words that are often names stay searchable.
STOP = frozenset(
    "an and are at be but by can could did does for had has have how me my of or our should so that the their them"
    " there these they this to was we were what which who why would you your".split())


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


def in_list(namespaces: list[str]) -> str:
    return ",".join("?" * len(namespaces))


def honours_id(ns: str, nid: str) -> bool:
    """A note may hide another by exact id; a team note, which a cloned repository wrote, only within its own team."""
    return not ns.startswith("team:") or nid.startswith(safe_name(ns) + ":")


def hidden_rule(db, namespaces: list[str]):
    """Exact ids are superseded from any visible note (from a team note only within its team); stems and titles only
    from a note in the same namespace."""
    by_id: dict[str, set[str]] = defaultdict(set)
    by_name: dict[tuple[str, str], set[str]] = defaultdict(set)
    q = f"SELECT id, ns, supersedes FROM notes WHERE supersedes != '' AND ns IN ({in_list(namespaces)})"
    for sid, sns, sup in db.execute(q, namespaces):
        for t in sup.split("\n"):
            if t:
                if honours_id(sns, t):
                    by_id[t].add(sid)
                by_name[(sns, t)].add(sid)

    def hidden(nid: str, ns: str, stem: str, title: str) -> bool:
        by = by_id.get(nid, set()) | by_name.get((ns, stem), set()) | by_name.get((ns, title), set())
        return bool(by - {nid})  # a note never hides itself

    return hidden
