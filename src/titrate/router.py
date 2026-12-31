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
import time
from pathlib import Path

from second_brain.files import cache_dir, display_path, network_path, plain_path, which  # noqa: F401  (from here too)

from . import match
from .match import (  # noqa: F401  (some are taken from here by the rest of Titrate)
    INDEX_VERSION,
    NAME_WEIGHT,
    TRIGGERS,
    Hit,
    candidates,
    fingerprint,
    route,
    suggest,
    words,
)
from .skills import MINE, SkillInfo, content_root, discover, load_yaml, mine_dir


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
        own = sorted(set(terms))
        for request in examples.get(s.name, []):
            terms += words(request)
        tf: dict[str, int] = {}
        for t in terms:
            tf[t] = tf.get(t, 0) + 1
        docs.append({"name": s.name, "path": plain_path(s.path / "SKILL.md"), "summary": s.summary,
                     "tf": tf, "len": len(terms), "own": own})
    n = max(1, len(docs))
    df: dict[str, int] = {}
    for d in docs:
        for t in d["tf"]:
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
    avg = sum(d["len"] for d in docs) / n
    return {"v": INDEX_VERSION, "docs": docs, "idf": idf, "avg": avg}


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


def packs_mark(packs: list[str] | None) -> str:
    return "" if packs is None else hashlib.sha256(",".join(sorted(packs)).encode()).hexdigest()[:8]


def load_index(root: Path | None = None, cache: Path | None = None, packs: list[str] | None = None,
               mine: bool | None = None) -> dict:
    """The index for the skills under root, rebuilt only when a skill, its trigger cases or the chosen packs change.

    packs limits the index to those groups (role ids, or "curated"); None means every skill. Word weights always
    come from every skill, so a match scores the same however few packs are chosen and the thresholds still apply.
    """
    mine = root is None if mine is None else mine
    root = root or content_root()
    cache = cache or cache_dir()
    content = fingerprint(str(root), str(mine_dir()) if mine else None)
    path = cache / f"router-{content}{packs_mark(packs)}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    match.building = True
    try:
        return _make_index(root, cache, path, content, packs, mine)
    finally:
        match.building = False


def _make_index(root: Path, cache: Path, path: Path, content: str, packs: list[str] | None, mine: bool) -> dict:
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

    try:   # any message will do; from the home folder, so that no project's packs count
        subprocess.run([exe, "hook", "claude-code"], input='{"prompt": "x"}', text=True, cwd=Path.home(),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass   # the hook builds it when it is missing
