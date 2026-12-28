"""Burette, the local skill router: pick the skills a request needs, with no model call and no network.

Scoring is BM25 over each skill's name (weighted three times), its description and its example requests from the
library's trigger cases, so the everyday words people use point to the right skill. Three ways to use it:

- route(): for automatic hints. Suggests the top skill only when it scores well and matches several request words,
  plus a second one when the two are nearly tied. Tuned so near misses rarely load a skill.
- suggest(): what the hook shows. The hint of route(), or, when nothing stands out, the names of up to three
  possible skills for the AI to choose from.
- candidates(): for an AI that asks for help finding a skill. Returns the best few by score, no thresholds.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import time
from pathlib import Path

from second_brain.files import cache_dir, display_path, network_path, plain_path, which  # noqa: F401  (from here too)

from .skills import CURATED, MINE, SkillInfo, content_root, discover, load_yaml, mine_dir, mine_files

# Chosen by leave-one-out cross-validation on the trigger cases for accuracy first: when the hint fires it should be
# right about 85 percent of the time, with near misses loading a skill under 1 percent. Requests it stays quiet on
# are still covered by candidates(), which an AI can ask for.
MAX_HITS, MIN_SCORE, MIN_TERMS = 2, 12.0, 4
CLOSE = 0.85        # a second skill is suggested too when it scores at least this share of the first
RATIO = 1.2         # otherwise the best skill must beat the runner-up by this factor
# When there is no hint, the skills worth naming as possible. The best one needs this score, lower for a request of up to
# three meaningful words since those cannot add up to more, this many matching words and this share of the request's
# word weight. The others need this share of its score. Chosen on the trigger cases and the dev sets.
MAX_POSSIBLE, POSSIBLE_SCORE, POSSIBLE_SHORT_SCORE, SHORT_WORDS = 3, 10.0, 8.0, 3
POSSIBLE_TERMS, POSSIBLE_COVER, POSSIBLE_SHARE = 2, 0.65, 0.7
NAME_WEIGHT = 3     # the name is the strongest signal
INDEX_VERSION = 3
TRIGGERS = ("evals", "triggers")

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


def load_examples(root: Path, mine: bool = False) -> dict[str, list[str]]:
    """Example requests per skill, from the library's trigger cases and, with mine, each of the user's own skills'
    triggers.yml. Malformed files are skipped: they only cost recall."""
    examples: dict[str, list[str]] = {}
    own = sorted((mine_dir() / "skills").glob("*/triggers.yml")) if mine else []
    for path in sorted(root.joinpath(*TRIGGERS).glob("*.yml")) + own:
        try:
            data = load_yaml(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict) or not isinstance(data.get("should_trigger"), list):
            continue
        name = path.parent.name if path.name == "triggers.yml" else data.get("skill") if isinstance(data.get("skill"), str) else path.stem
        if name in examples:   # a library skill keeps its own examples
            continue
        examples[name] = [e for e in data["should_trigger"] if isinstance(e, str) and e.strip()]
    return examples


def build_index(skills: list[SkillInfo], examples: dict[str, list[str]] | None = None) -> dict:
    examples = examples or {}
    docs = []
    for s in skills:
        terms = words(s.description) + words(s.name.replace("-", " ")) * NAME_WEIGHT
        for request in examples.get(s.name, []):
            terms += words(request)
        tf: dict[str, int] = {}
        for t in terms:
            tf[t] = tf.get(t, 0) + 1
        docs.append({"name": s.name, "path": plain_path(s.path / "SKILL.md"), "summary": s.summary,
                     "tf": tf, "len": len(terms)})
    n = max(1, len(docs))
    df: dict[str, int] = {}
    for d in docs:
        for t in d["tf"]:
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    avg = sum(d["len"] for d in docs) / n
    return {"v": INDEX_VERSION, "docs": docs, "idf": idf, "avg": avg}


class Hit:
    __slots__ = ("name", "score", "summary", "path")

    def __init__(self, name: str, score: float, summary: str, path: str) -> None:
        self.name, self.score, self.summary, self.path = name, score, summary, path

    def __repr__(self) -> str:
        return f"Hit({self.name!r}, {self.score})"


def _ranked(index: dict, prompt: str) -> list[tuple[float, int, dict]]:
    """(score, matched words, doc) for every skill with any match, best first."""
    text = request_text(prompt[:4000])
    q = set(words(text))
    low = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
    out = []
    for d in index["docs"]:
        s, hits = 0.0, 0
        for t in q:
            f = d["tf"].get(t)
            if f:
                hits += 1
                s += index["idf"].get(t, 0) * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * d["len"] / index["avg"]))
        if " %s " % d["name"].replace("-", " ") in low:
            s, hits = s + 10, hits + MIN_TERMS            # named explicitly
        if s > 0:
            out.append((round(s, 2), hits, d))
    out.sort(key=lambda x: -x[0])
    return out


def route(index: dict, prompt: str) -> list[Hit]:
    """Skills to suggest automatically: the confident best match, and a near tie; empty when unsure."""
    return _hits(_clear(_ranked(index, prompt)))


def suggest(index: dict, prompt: str) -> tuple[list[Hit], bool]:
    """(skills, whether they are a hint). When not, they are only possible: the AI has to judge whether one fits."""
    ranked = _ranked(index, prompt)
    clear = _clear(ranked)
    if clear or not ranked:
        return _hits(clear), True
    best, terms, doc = ranked[0]
    length, cover = _fit(index, prompt, doc)
    if (best < (POSSIBLE_SHORT_SCORE if length <= SHORT_WORDS else POSSIBLE_SCORE) or terms < POSSIBLE_TERMS
            or cover < POSSIBLE_COVER):
        return [], False
    return _hits([r for r in ranked[:MAX_POSSIBLE] if r[0] >= POSSIBLE_SHARE * best]), False


def _fit(index: dict, prompt: str, doc: dict) -> tuple[int, float]:
    """(meaningful words in the request, the share of their weight this skill matches). A word that no skill knows
    weighs as much as the rarest one."""
    asked, rarest = set(words(request_text(prompt[:4000]))), max(index["idf"].values())
    weight = {t: index["idf"].get(t, rarest) for t in asked}
    return len(asked), sum(w for t, w in weight.items() if t in doc["tf"]) / (sum(weight.values()) or 1)


def _hits(ranked: list[tuple[float, int, dict]]) -> list[Hit]:
    return [Hit(d["name"], s, d["summary"], d["path"]) for s, _, d in ranked]


def _clear(ranked: list[tuple[float, int, dict]]) -> list[tuple[float, int, dict]]:
    if not ranked or ranked[0][0] < MIN_SCORE or ranked[0][1] < MIN_TERMS:
        return []
    picked = [ranked[0]]
    if len(ranked) > 1:
        s1, (s2, h2, _) = ranked[0][0], ranked[1]
        if s2 >= CLOSE * s1 and s2 >= MIN_SCORE and h2 >= MIN_TERMS:
            picked.append(ranked[1])
        elif s1 < RATIO * s2:
            return []   # a near tie with a weak runner-up is ambiguous: stay quiet and let candidates() handle it
    return picked[:MAX_HITS]


def candidates(index: dict, prompt: str, limit: int = 5) -> list[Hit]:
    """The best few skills by score, with no thresholds, for an AI that is looking for a skill."""
    return _hits(_ranked(index, prompt)[:limit])


def _entries(folder: str) -> list[str]:
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def _fingerprint(root: Path, mine: bool) -> str:
    """Changes when a skill or its example requests change. Runs on every message, so the library's files are not
    opened: their size, times and file number are compared.

    The modification time alone is not enough, because wheels install with fixed ones, and an upgrade may edit a
    description without changing its size. An upgrade writes new files, though, which get a new creation (or, on
    Linux and macOS, change) time and file number. The user's own skills are few and edited by hand, so those are read.
    """
    top, digest = str(root), hashlib.sha256(f"{INDEX_VERSION} {root}".encode())
    skills, curated = os.path.join(top, "skills"), os.path.join(top, CURATED)
    groups = [os.path.join(skills, g) for g in _entries(skills)] + [curated, os.path.join(curated, "share-alike")]
    paths = [os.path.join(g, s, "SKILL.md") for g in groups for s in _entries(g)]
    triggers = os.path.join(top, *TRIGGERS)
    for path in paths + [os.path.join(triggers, n) for n in _entries(triggers) if n.endswith(".yml")]:
        try:
            st = os.stat(path)
        except OSError:   # a folder without a skill, or a plain file beside the folders
            continue
        digest.update(f"{path} {st.st_size} {st.st_mtime_ns} {st.st_ctime_ns} {st.st_ino}\n".encode("utf-8", "replace"))
    for f in mine_files() + sorted((mine_dir() / "skills").glob("*/triggers.yml")) if mine else []:
        digest.update(str(f).encode("utf-8", "replace") + b"\0")
        try:
            digest.update(f.read_bytes())
        except OSError:
            digest.update(b"\0missing")
    return digest.hexdigest()[:16]


def printable(text: str) -> str:
    """Text that may hold file names or note titles, safe to show in a terminal: no escape codes."""
    return "".join(c if c.isprintable() or c == "\n" else " " for c in text)


def is_titrate(command) -> bool:
    """A command of Titrate's own, under any name `titrate install --exe` was given; the second brain connects itself."""
    name = Path(str(command)).stem.lower()
    return name.startswith("titrate") and not name.startswith("titrate-second-brain")


def write_atomic(path: Path, text: str, newline: str | None = None, private: bool = False) -> None:
    """Write via a temporary file and a rename, so a concurrent reader never sees half a file.

    A symlinked file (dotfile managers) is written through to its target, and the file's permissions are kept.
    newline="" writes the line endings in text exactly as they are. private: a new file is readable by this user
    only (POSIX mode 0600). The temporary file always is, from the moment it exists, since settings may hold keys;
    Windows ignores modes.
    """
    path = path.resolve() if path.is_symlink() else path
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0)
        with open(os.open(tmp, flags, 0o600), "w", encoding="utf-8", newline=newline) as f:
            f.write(text)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode)
        elif not private and os.name != "nt":
            mask = os.umask(0o077)
            os.umask(mask)
            os.chmod(tmp, 0o666 & ~mask)
        for wait in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, None):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:   # Windows, while another program reads the file, which takes a moment
                if os.name != "nt" or wait is None:
                    raise
                time.sleep(wait)
    finally:
        tmp.unlink(missing_ok=True)


def load_index(root: Path | None = None, cache: Path | None = None, packs: list[str] | None = None,
               mine: bool | None = None) -> dict:
    """The index for the skills under root, rebuilt only when a skill, its trigger cases or the chosen packs change.

    packs limits the index to those groups (role ids, or "curated"); None means every skill. Word weights always
    come from every skill, so a match scores the same however few packs are chosen and the thresholds still apply.
    """
    mine = root is None if mine is None else mine
    root = root or content_root()
    cache = cache or cache_dir()
    content = _fingerprint(root, mine)
    key = content + ("" if packs is None else hashlib.sha256(",".join(sorted(packs)).encode()).hexdigest()[:8])
    path = cache / f"router-{key}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    skills = discover(root, mine)
    names = {s.name for s in skills}
    index = build_index(skills, {n: ex for n, ex in load_examples(root, mine).items() if n in names})
    if packs is not None:
        chosen = {s.name for s in skills if s.group in packs or s.group == MINE}
        index["docs"] = [d for d in index["docs"] if d["name"] in chosen]
    try:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)   # the hook keeps its seen files here too
        write_atomic(path, json.dumps(index))
        for old in cache.glob("router-*.json"):
            # Indexes for other pack sets of the same skills stay, so projects with different packs never rebuild.
            if not old.name.startswith(f"router-{content}"):
                old.unlink(missing_ok=True)
    except OSError:
        pass  # a read-only cache only costs speed
    return index


def prepare(exe: str) -> None:
    """Has the installed command build its index during setup, so that the first message does not wait for it. Not this
    process: under uvx or npx it runs from another copy of the library, whose index the hook would not use."""
    import subprocess

    try:   # any request will do; from the home folder, so that no project's packs count
        subprocess.run([exe, "route", "--json", "x"], cwd=Path.home(), stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass   # the hook builds it when it is missing
