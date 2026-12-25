"""Find and read the skills that ship with Titrate (from the ai-skills-library repository)."""

from __future__ import annotations

import os
import re
from pathlib import Path

FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", re.DOTALL)
CURATED = "curated"
MINE = "mine"   # the group of the user's own skills, which every pack choice includes


def split_front_matter(text: str) -> tuple[dict, str]:
    """Return (front matter, body). Raises ValueError when the front matter is missing or invalid."""
    import yaml  # imported here so the router hook skips it on a cache hit

    match = FRONT_MATTER.match(text.lstrip(chr(0xFEFF)))
    if not match:
        raise ValueError("missing YAML front matter delimited by --- lines")
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise ValueError(f"front matter is not valid YAML: {exc}") from exc
    if not isinstance(meta, dict):
        raise ValueError("front matter must be a YAML mapping")
    return meta, match.group(2)


def first_sentence(text: str) -> str:
    match = re.match(r"(.+?[.!?])(\s|$)", text.strip(), re.DOTALL)
    return (match.group(1) if match else text).strip()


def _long_path(path: Path) -> Path:
    # Windows refuses paths over 260 characters without the extended-length prefix, and a deep virtual
    # environment plus long skill folder names crosses that limit.
    prefix = chr(92) * 2 + "?" + chr(92)
    if os.name == "nt" and not str(path).startswith(chr(92) * 2):
        return Path(prefix + str(path))
    return path


def content_root() -> Path:
    """Folder holding skills/ and curated/: bundled in an installed wheel, the library submodule in a checkout."""
    bundled = Path(__file__).resolve().parent / "_content"
    if (bundled / "skills").is_dir():
        return _long_path(bundled)
    checkout = Path(__file__).resolve().parents[2] / "library"
    if (checkout / "skills" / "roles.yml").is_file():
        return _long_path(checkout)
    raise FileNotFoundError(
        "Titrate skills not found. In a checkout run `git submodule update --init`; otherwise reinstall titrate-ai."
    )


class SkillInfo:
    # A plain class rather than a dataclass: importing dataclasses costs about 50 ms on every routed request.
    __slots__ = ("name", "description", "group", "path")

    def __init__(self, name: str, description: str, group: str, path: Path) -> None:
        self.name, self.description, self.group, self.path = name, description, group, path

    def __repr__(self) -> str:
        return f"SkillInfo({self.name!r}, group={self.group!r})"

    @property
    def summary(self) -> str:
        return first_sentence(self.description)


def _read(skill_md: Path, group: str) -> SkillInfo:
    meta, _ = split_front_matter(skill_md.read_text(encoding="utf-8"))
    return SkillInfo(
        name=str(meta.get("name") or skill_md.parent.name),
        description=str(meta.get("description") or "").strip(),
        group=group,
        path=skill_md.parent,
    )


def terse_forms(root: Path | None = None, skills: list[SkillInfo] | None = None) -> dict[str, str]:
    """Terse descriptions that won their A/B test and still match the description they were written from."""
    import hashlib

    import yaml

    root = root or content_root()
    path = root / "terse" / "descriptions.yml"
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return {}   # terse forms are optional: a damaged file only means plain descriptions
    if not isinstance(data, list):
        return {}
    current = {s.name: s.description for s in (skills if skills is not None else discover(root))}
    forms = {}
    for e in data:
        if not isinstance(e, dict) or e.get("use") != "terse" or not isinstance(e.get("skill"), str):
            continue
        name, text, source = e["skill"], e.get("terse"), e.get("source")
        if name not in current or not isinstance(text, str) or not text.strip() or not isinstance(source, str):
            continue
        if source == hashlib.sha256(current[name].encode("utf-8")).hexdigest()[:12]:
            forms[name] = text.strip()
    return forms


def roles(root: Path | None = None) -> list[dict]:
    import yaml

    root = root or content_root()
    return yaml.safe_load((root / "skills" / "roles.yml").read_text(encoding="utf-8")) or []


def _curated_files(root: Path) -> list[Path]:
    return sorted((root / CURATED).glob("*/SKILL.md")) + sorted((root / CURATED).glob("share-alike/*/SKILL.md"))


def mine_dir() -> Path:
    """The user's own skills and agents: user data that updates never touch and uninstall never deletes."""
    from .config import config_dir

    return config_dir() / "mine"


def mine_files() -> list[Path]:
    return sorted((mine_dir() / "skills").glob("*/SKILL.md"))


def skill_files(root: Path | None = None, mine: bool | None = None) -> list[Path]:
    """Every SKILL.md under root, and the user's own unless mine is False, without parsing any of them."""
    mine = root is None if mine is None else mine
    root = root or content_root()
    return sorted(root.glob("skills/*/*/SKILL.md")) + _curated_files(root) + (mine_files() if mine else [])


def mine_skills(taken: set[str]) -> tuple[list[SkillInfo], list[tuple[Path, str]]]:
    """(the user's own skills, each one left out with why). A name the library already uses stays the library's."""
    found, problems = [], []
    for skill_md in mine_files():
        try:
            meta, _ = split_front_matter(skill_md.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            problems.append((skill_md, f"cannot be read ({exc})"))
            continue
        name, description = meta.get("name"), meta.get("description")
        if name != skill_md.parent.name or not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", skill_md.parent.name):
            problems.append((skill_md, "its name must match its folder name, in lowercase words joined by hyphens"))
        elif name in taken:
            problems.append((skill_md, f"a library skill is already called {name}"))
        elif not isinstance(description, str) or not description.strip():
            problems.append((skill_md, "it has no description, so the router cannot match it"))
        else:
            found.append(SkillInfo(name, description.strip(), MINE, skill_md.parent))
            taken = taken | {name}
    return found, problems


def discover(root: Path | None = None, mine: bool | None = None) -> list[SkillInfo]:
    """Every skill: original skills by role in roles.yml order, curated skills by name, then the user's own (unless
    mine is False; by default only when root is the bundled library)."""
    mine = root is None if mine is None else mine
    root = root or content_root()
    found = []
    for role in roles(root):
        role_dir = root / "skills" / role["id"]
        for skill_md in sorted(role_dir.glob("*/SKILL.md")):
            found.append(_read(skill_md, role["id"]))
    found += sorted((_read(p, CURATED) for p in _curated_files(root)), key=lambda s: s.name)
    if mine:
        found += mine_skills({s.name for s in found})[0]
    return found
