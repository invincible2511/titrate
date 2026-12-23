"""Local skill routing: pick the one or two skills a request needs, with no model call and no network.

Scoring is BM25 over each skill's name and description, with the name weighted three times. Every wrong
suggestion costs tokens in every session, so a skill is suggested only when the match is anchored on what it is
about: a name word no other skill uses, two of its name words, a product or acronym it names, or its full name.
Verbs every description shares ("write", "review", "plan") are never enough on their own.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

from .skills import SkillInfo, content_root, discover, skill_files

MAX_HITS, MIN_SCORE, MIN_TERMS = 2, 5.0, 2
REL = 0.6           # a second hit must score at least this share of the first
NAME_DF = 1         # a name word anchors only if no other skill's text uses it
TECH_DF = 5         # a product name or acronym anchors if at most this many skills mention it
INDEX_VERSION = 1

# NLTK English stopwords plus request filler: ordinary vocabulary is never routing evidence.
STOP = set("""i me my myself we our ours ourselves you your yours yourself yourselves he him his himself she her hers
herself it its itself they them their theirs themselves what which who whom this that these those am is are was were be
been being have has had having do does did doing a an the and but if or because as until while of at by for with about
against between into through during before after above below to from up down in out on off over under again further
then once here there when where why how all any both each few more most other some such no nor not only own same so
than too very s t can will just don should now d ll m o re ve y ain aren couldn didn doesn hadn hasn haven isn ma
mightn mustn needn shan shouldn wasn weren won wouldn also please ok via use used uses using want wants make need get
like""".split())
PASTE = re.compile(r"<pasted_content[^>]*>(.*?)</pasted_content[^>]*>", re.S)
NOISE = re.compile(r"https?://\S+|(?:~|\.{0,2})/[\w./-]+|`[^`]*`")
TECH = re.compile(r"(?:(?<=[a-z0-9,])\s+([A-Z][\w+#]*)|\b([a-z][a-z+#]*\d[\w+#]*))")   # mid-sentence capital, or k6


def stem(word: str) -> str:
    """Light suffix stripping; it only has to map request and description forms of a word to the same key."""
    for suf, rep in (("ations", "at"), ("ation", "at"), ("ators", "at"), ("ator", "at"), ("ies", "y"), ("sses", "ss"),
                     ("ing", ""), ("ed", ""), ("ers", ""), ("er", ""), ("ors", ""), ("or", ""), ("es", ""), ("s", ""),
                     ("e", "")):
        if word.endswith(suf) and len(word) - len(suf) >= 3 and not (
            suf in ("s", "es") and word[-2:] in ("ss", "us", "is")
        ):
            word = word[: len(word) - len(suf)] + rep
            if suf in ("ing", "ed") and len(word) > 3 and word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]
            break
    return word


def words(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9][a-z0-9+#]*", text.lower())
    return [stem(w) for w in tokens if w not in STOP and len(w) > 1 and not w.isdigit()]


def request_text(prompt: str) -> str:
    """The user's own words; pasted material only counts when the user typed almost nothing around it."""
    own = PASTE.sub(" ", prompt)
    if len(words(NOISE.sub(" ", own))) < 4:
        pasted = " ".join(PASTE.findall(prompt))
        own += " " + " ".join(pasted.split()[:40])
    return NOISE.sub(" ", own)


def plain_path(path: Path | str) -> str:
    """The absolute path without the Windows extended-length prefix, as tools and people expect it."""
    text = str(path)
    prefix = chr(92) * 2 + "?" + chr(92)
    return text[len(prefix):] if text.startswith(prefix) else text


def display_path(path: Path | str) -> str:
    """A shorter path for people to read: the home folder shown as ~. Not for tools, which need absolute paths."""
    text = plain_path(path)
    home = str(Path.home())
    if len(home) <= 3 or len(text) < len(home):     # a root home such as / or C: would shorten every path
        return text
    head = text[: len(home)]
    at_boundary = len(text) == len(home) or text[len(home)] in ("/", chr(92))
    return "~" + text[len(home):] if at_boundary and os.path.normcase(head) == os.path.normcase(home) else text


def build_index(skills: list[SkillInfo]) -> dict:
    docs = []
    plain = set(re.findall(r"(?<![\w-])[a-z][a-z+#]+", " ".join(s.description for s in skills)))
    for s in skills:
        name_terms = words(s.name.replace("-", " "))
        terms = words(s.description) + name_terms * 3          # the name is the strongest signal
        # product names and acronyms: capitalised mid-sentence and never used as an ordinary lowercase word
        found = (a or b for a, b in TECH.findall(s.description))
        tech = set(words(" ".join(w for w in found if w.isupper() or w.lower() not in plain)))
        docs.append({"name": s.name, "path": plain_path(s.path / "SKILL.md"), "summary": s.summary,
                     "terms": terms, "name_terms": name_terms, "tech": sorted(tech)})
    n = max(1, len(docs))
    df: dict[str, int] = {}
    for d in docs:
        for t in set(d["terms"]):
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    avg = sum(len(d["terms"]) for d in docs) / n
    for d in docs:
        d["anchors"] = sorted({t for t in d["name_terms"] if df[t] <= NAME_DF} | {t for t in d["tech"] if df[t] <= TECH_DF})
        d["brand"] = sorted(set(d["name_terms"]) & set(d["tech"]))   # a product the skill is named after
    return {"v": INDEX_VERSION, "docs": docs, "idf": idf, "avg": avg}


class Hit:
    __slots__ = ("name", "score", "summary", "path")

    def __init__(self, name: str, score: float, summary: str, path: str) -> None:
        self.name, self.score, self.summary, self.path = name, score, summary, path

    def __repr__(self) -> str:
        return f"Hit({self.name!r}, {self.score})"


def route(index: dict, prompt: str) -> list[Hit]:
    """At most MAX_HITS skills for this request, best first; empty when nothing is a confident match."""
    text = request_text(prompt[:4000])
    q = set(words(text))
    low = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
    scored = []
    for d in index["docs"]:
        tf: dict[str, int] = {}
        for t in d["terms"]:
            tf[t] = tf.get(t, 0) + 1
        s, hits, anchored = 0.0, 0, False
        for t in q:
            if t in tf:
                hits += 1
                anchored = anchored or t in d["anchors"]
                f = tf[t]
                s += index["idf"].get(t, 0) * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * len(d["terms"]) / index["avg"]))
        if " %s " % d["name"].replace("-", " ") in low:
            s, hits, anchored = s + 10, hits + MIN_TERMS, True            # named explicitly
        named = sum(1 for t in set(d["name_terms"]) if t in q)
        if named >= 2 or any(t in q for t in d["brand"]):
            anchored, hits = True, max(hits, MIN_TERMS)
        if anchored and hits >= MIN_TERMS and s >= MIN_SCORE:
            scored.append((round(s, 2), d))
    scored.sort(key=lambda x: -x[0])
    top = [x for x in scored[:MAX_HITS] if x[0] >= REL * scored[0][0]] if scored else []
    return [Hit(d["name"], s, d["summary"], d["path"]) for s, d in top]


def cache_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "titrate" / "Cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "titrate"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "titrate"


def _fingerprint(files: list[Path]) -> str:
    # Hashes the raw bytes rather than trusting times: wheels install with fixed timestamps, so an upgrade that
    # edits a description without changing its size would otherwise keep a stale index. No YAML is parsed.
    digest = hashlib.sha256(str(INDEX_VERSION).encode())
    for f in files:
        digest.update(str(f).encode() + b"\0")
        try:
            digest.update(f.read_bytes())
        except OSError:
            digest.update(b"\0missing")
    return digest.hexdigest()[:16]


def write_atomic(path: Path, text: str) -> None:
    """Write via a temporary file and a rename, so a concurrent reader never sees half a file."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_index(root: Path | None = None, cache: Path | None = None) -> dict:
    """The index for the skills under root, rebuilt only when a SKILL.md is added, removed or changed."""
    root = root or content_root()
    cache = cache or cache_dir()
    path = cache / f"router-{_fingerprint(skill_files(root))}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    index = build_index(discover(root))
    try:
        cache.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps(index))
        for old in cache.glob("router-*.json"):
            if old != path:
                old.unlink(missing_ok=True)
    except OSError:
        pass  # a read-only cache only costs speed
    return index
