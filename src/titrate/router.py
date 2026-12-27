"""Burette, the local skill router: pick the skills a request needs, with no model call and no network.

Scoring is BM25 over each skill's name (weighted three times), its description and its example requests from the
library's trigger cases, so the everyday words people use point to the right skill. Two ways to use it:

- route(): for automatic hints. Suggests the top skill only when it scores well and matches several request words,
  plus a second one when the two are nearly tied. Tuned so near misses rarely load a skill.
- candidates(): for an AI that asks for help finding a skill. Returns the best few by score, no thresholds.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

from .skills import MINE, SkillInfo, content_root, discover, mine_dir, skill_files

# Chosen by leave-one-out cross-validation on the trigger cases for accuracy first: when the hint fires it should be
# right about 85 percent of the time, with near misses loading a skill under 1 percent. Requests it stays quiet on
# are still covered by candidates(), which an AI can ask for.
MAX_HITS, MIN_SCORE, MIN_TERMS = 2, 12.0, 4
CLOSE = 0.85        # a second skill is suggested too when it scores at least this share of the first
RATIO = 1.2         # otherwise the best skill must beat the runner-up by this factor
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


def load_examples(root: Path, mine: bool = False) -> dict[str, list[str]]:
    """Example requests per skill, from the library's trigger cases and, with mine, each of the user's own skills'
    triggers.yml. Malformed files are skipped: they only cost recall."""
    import yaml

    examples: dict[str, list[str]] = {}
    own = sorted((mine_dir() / "skills").glob("*/triggers.yml")) if mine else []
    for path in sorted(root.joinpath(*TRIGGERS).glob("*.yml")) + own:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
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
    ranked = _ranked(index, prompt)
    if not ranked or ranked[0][0] < MIN_SCORE or ranked[0][1] < MIN_TERMS:
        return []
    picked = [ranked[0]]
    if len(ranked) > 1:
        s1, (s2, h2, _) = ranked[0][0], ranked[1]
        if s2 >= CLOSE * s1 and s2 >= MIN_SCORE and h2 >= MIN_TERMS:
            picked.append(ranked[1])
        elif s1 < RATIO * s2:
            return []   # a near tie with a weak runner-up is ambiguous: stay quiet and let candidates() handle it
    return [Hit(d["name"], s, d["summary"], d["path"]) for s, _, d in picked[:MAX_HITS]]


def candidates(index: dict, prompt: str, limit: int = 5) -> list[Hit]:
    """The best few skills by score, with no thresholds, for an AI that is looking for a skill."""
    return [Hit(d["name"], s, d["summary"], d["path"]) for s, _, d in _ranked(index, prompt)[:limit]]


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


def which(name: str, path: str | None = None) -> str | None:
    """The command called name in the folders of PATH. shutil.which and Windows itself look in the current folder first,
    where a cloned repository may have put a program of that name; folders that are not absolute are the same trap."""
    endings = [""]
    if os.name == "nt" and not os.path.splitext(name)[1]:
        endings = [e for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(";") if e]
    for folder in (os.environ.get("PATH", "") if path is None else path).split(os.pathsep):
        folder = folder.strip('"')
        if os.path.isabs(folder):
            for ending in endings:
                full = os.path.join(folder, name + ending)
                if os.path.isfile(full) and os.access(full, os.X_OK):
                    return full
    return None


def network_path(path: Path | str) -> bool:
    """A path to another computer (\\\\server\\share). On Windows only asking whether it exists connects there and may send
    the user's sign-in. Folders of WSL on this computer look the same but are local."""
    text = str(path).replace("/", chr(92)).lower()
    local = ("\\\\wsl.localhost\\", "\\\\wsl$\\")
    drive = text.startswith("\\\\?\\") and text[5:6] == ":"
    return os.name == "nt" and text.startswith("\\\\") and not text.startswith(local) and not drive


def printable(text: str) -> str:
    """Text that may hold file names or note titles, safe to show in a terminal: no escape codes."""
    return "".join(c if c.isprintable() or c == "\n" else " " for c in text)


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
    files = skill_files(root, mine) + sorted(root.joinpath(*TRIGGERS).glob("*.yml"))
    files += sorted((mine_dir() / "skills").glob("*/triggers.yml")) if mine else []
    content = _fingerprint(files)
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
