"""Memory settings: the [memory] table of titrate.toml, all paths expanded, sane defaults for a single user.

Same meaning as knowledge-mcp's config.toml, so a store can be shared with it: `[memory]` holds its top-level keys and
`[memory.projects.<name>]` its `[projects.<name>]` tables.
"""

from __future__ import annotations

import hashlib
import os
import re
import urllib.parse
from pathlib import Path

GLOBAL = "global"
SKIP_DIRS = {"node_modules", ".git", "__pycache__"}
WINDOWS = os.name == "nt"


class MemoryOff(RuntimeError):
    """Memory is off in titrate.toml."""


def _path(p: str | os.PathLike) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(p)))).resolve()


def _slashes(text: str) -> str:
    # Windows accepts both separators; globs are matched against forward-slash paths everywhere
    return text.replace("\\", "/") if WINDOWS else text


def glob_regex(pattern: str) -> re.Pattern:
    """`**/` spans zero or more folders, a trailing `**` everything below; `*`, `?` and `[...]` stay in one part."""
    out, i, n = [], 0, len(pattern)
    while i < n:
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        elif pattern[i] == "[" and (end := pattern.find("]", i + 2)) != -1:
            body = pattern[i + 1:end]
            neg = body[:1] in ("!", "^")
            body = body[1:] if neg else body
            out.append("[" + ("^/" if neg else "") + body.replace("\\", "\\\\").replace("[", "\\[") + "]")
            i = end + 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out), re.S | (re.I if WINDOWS else 0))


def normal_glob(glob: str) -> str:
    """`./x` is `x`, `a//b` is `a/b`; a trailing `/` means the whole folder (`drafts/` and `drafts/**/` ->
    `drafts/**`); `~` is expanded."""
    g = _slashes(glob.strip())
    if g.startswith("~"):
        g = _slashes(os.path.expanduser(g))
    unc = WINDOWS and g.startswith("//")  # //server/share is a network path on Windows, not /server/share
    g = ("/" if unc else "") + re.sub(r"/{2,}", "/", g)
    while g.startswith("./"):
        g = g[2:]
    if g.endswith("**/"):
        g = g[:-1]
    elif g.endswith("/"):
        g += "**"
    return g


def _absolute(glob: str) -> bool:
    return glob.startswith("/") or (WINDOWS and re.match(r"[A-Za-z]:/", glob) is not None)


class Exclude:
    """A project's exclude globs. An absolute glob (`/...`, `C:/...` or `~...`) is matched against the absolute path
    as walked (source path as configured, resolved); any other glob against the path relative to the source root the
    file was found under (a file source: its name), so `**/wc/**` can never drop a whole source under a `wc` folder."""

    def __init__(self, patterns: list[str] = ()):
        self.patterns = [normal_glob(p) for p in patterns]
        self._files = [(p, _compiled(p)) for p in self.patterns]
        # `X/**` excludes all below a folder X matches, so the walk can skip X without listing it
        self._dirs = [(p, _compiled(p[:-3])) for p in self.patterns if p.endswith("/**") and len(p) > 3]

    def __bool__(self) -> bool:
        return bool(self.patterns)

    def match(self, rel: str | None, path: Path | str) -> str | None:
        """The first glob that excludes this file, or None."""
        return self._first(self._files, rel, path)

    def match_dir(self, rel: str | None, path: Path | str) -> str | None:
        """The first glob that excludes everything under this folder, or None. rel None: the source root itself."""
        return self._first(self._dirs, rel, path)

    @staticmethod
    def _first(rules, rel, path) -> str | None:
        full = _slashes(os.fsdecode(path))
        for p, r in rules:
            if r.fullmatch(full) if _absolute(p) else (rel is not None and r.fullmatch(rel)):
                return p
        return None


def _compiled(glob: str) -> re.Pattern:
    try:
        return glob_regex(glob)
    except re.error as e:
        raise ValueError(f"{glob!r}: {e}") from None


class Project:
    __slots__ = ("name", "match", "sources", "write_dir", "exclude")

    def __init__(self, name: str, match: list[str] | None = None, sources: list[Path] | None = None,
                 write_dir: Path | None = None, exclude: Exclude | None = None) -> None:
        self.name, self.match, self.sources = name, list(match or []), list(sources or [])
        self.write_dir, self.exclude = write_dir, exclude or Exclude()


class Config:
    def __init__(self, data_dir: Path, backup_dir: Path | None = None, projects: dict[str, Project] | None = None,
                 enabled: bool = False, recall: bool = True, min_free_gb: float = 5.0, warn_free_gb: float = 15.0,
                 snapshot_keep_days: int = 30, refresh_seconds: float = 30.0, backup_every_hours: float = 24.0,
                 disk_paths: list[Path] | None = None, fade_days: int = 180) -> None:
        self.data_dir, self.backup_dir, self.projects = data_dir, backup_dir, projects or {}
        self.enabled = enabled
        self.recall = recall  # note pointers in the Claude Code hook; only while enabled
        self.min_free_gb, self.warn_free_gb = min_free_gb, warn_free_gb
        self.snapshot_keep_days, self.refresh_seconds = snapshot_keep_days, refresh_seconds
        self.backup_every_hours = backup_every_hours
        self.disk_paths = list(disk_paths or [])
        self.fade_days = fade_days  # never-opened notes rank a little lower after this long; 0: never

    @property
    def db_path(self) -> Path:
        return self.data_dir / "index.db"

    def configured_write_dir(self, namespace: str) -> Path | None:
        p = self.projects.get(namespace)
        return p.write_dir if p and p.write_dir else None

    def write_dir(self, namespace: str) -> Path:
        p = self.projects.get(namespace)
        if p and p.write_dir:
            return p.write_dir
        return self.data_dir / "notes" / safe_name(namespace)

    def sources(self, namespace: str) -> list[Path]:
        p = self.projects.get(namespace)
        dirs = list(p.sources) if p else []
        # the default folder stays a source after a write_dir is configured: notes written there before still count
        for d in (self.write_dir(namespace), self.data_dir / "notes" / safe_name(namespace)):
            if d not in dirs:
                dirs.append(d)
        return dirs

    def exclude(self, namespace: str) -> Exclude:
        p = self.projects.get(namespace)
        return p.exclude if p else Exclude()

    def excluded_anywhere(self, path: Path, is_dir: bool) -> bool:
        """Any project's absolute glob matches: for entries outside every source, e.g. loose files in notes/."""
        return any((p.exclude.match_dir if is_dir else p.exclude.match)(None, path) for p in self.projects.values())

    def configured_sources(self, namespace: str) -> list[Path]:
        """Paths named in the settings: unlike the default notes folder, these must exist."""
        p = self.projects.get(namespace)
        if not p:
            return []
        return list(p.sources) + ([p.write_dir] if p.write_dir else [])

    def all_namespaces(self) -> tuple[list[str], list[str]]:
        names, odd, _, _ = self.namespace_scan()
        return names, odd

    def namespace_scan(self, find_stranded: bool = False) -> tuple[list[str], list[str], bool, list[str]]:
        """Configured namespaces plus the folders under data_dir/notes; folders that do not round-trip are reported.
        The flag is False when data_dir/notes could not be listed, so callers know namespaces may be missing.
        The last list names ignored entries that hold notes nothing indexes or backs up; looking inside ignored
        folders walks them, so only backup and drill ask for it (find_stranded), never the refresh on every read."""
        names = set(self.projects) | {GLOBAL}
        odd: list[str] = []
        stranded: list[str] = []
        complete = True
        notes = self.data_dir / "notes"
        loose: list[Path] = []
        odd_dirs: list[Path] = []
        try:
            for d in (notes.iterdir() if notes.is_dir() else ()):
                try:
                    is_dir = d.is_dir()
                except OSError:
                    is_dir = True  # unreachable (permissions, dead mount): keep it so the walk reports it
                if d.name.startswith("."):
                    continue
                if not is_dir:
                    if d.name.endswith(".md"):
                        loose.append(d)
                    continue
                if is_namespace_folder(d.name):
                    names.add(unsafe_name(d.name))
                else:
                    if not self.excluded_anywhere(d, is_dir=True):
                        odd.append(f"ignored folder {shown(d)}: not a namespace name this store writes")
                    odd_dirs.append(d)  # excluded or not, backup and drill still report notes nothing backs up
        except OSError as e:
            complete = False
            odd.append(f"cannot list {notes}: {e.strerror or e}")
        # whatever the indexer walks (configured paths, every namespace's folder) is indexed, so never stranded;
        # stored and freshly resolved forms both, since a path part may have become a symlink since load; a file
        # source counts by the suffix of the path the indexer walks, whichever form matches
        covering: dict[Path, bool] = {}
        if loose or (find_stranded and odd_dirs):
            for c in {c for ns in names for c in self.sources(ns)}:
                for f in (c, _resolved(c)):
                    covering[f] = covering.get(f, False) or c.suffix == ".md"
        for d in loose:
            quiet = self.excluded_anywhere(d, is_dir=False)
            if not os.path.exists(d):
                if os.path.islink(d) and not quiet:
                    odd.append(f"ignored file {shown(d)}: dangling symlink")
            elif not _covered(d, covering, is_file=True):
                if not quiet:
                    odd.append(f"ignored file {shown(d)}: notes belong in a namespace folder")
                stranded.append(shown(d))
        if find_stranded:
            stranded += [shown(d) for d in odd_dirs
                         if not _covered(d, covering, is_file=False) and _may_hold_markdown(d, covering)]
        return sorted(names), odd, complete, stranded


def shown(p: Path | str) -> str:
    """A path as printable one-line text even when its name is not valid UTF-8 or holds a line break."""
    return os.fsencode(p).decode("utf-8", "backslashreplace").replace("\n", "\\n").replace("\r", "\\r")


def _resolved(p: Path) -> Path:
    try:
        return p.resolve()
    except (OSError, RuntimeError):  # RuntimeError: a symlink loop
        return p


def _covered(p: Path, configured: dict[Path, bool], is_file: bool) -> bool:
    """The indexer reaches p from a configured source (paths are stored resolved). Mirrors iter_markdown:
    a file source counts only if the walked path is .md (the dict value); under a folder source no part may be
    hidden or in SKIP_DIRS."""
    r = _resolved(p)
    for c in configured:
        if r == c:
            if not is_file or configured[c]:
                return True
        elif r.is_relative_to(c):
            parts = r.relative_to(c).parts
            if any(x.startswith(".") or x in SKIP_DIRS for x in (parts[:-1] if is_file else parts)):
                continue
            if not is_file or (parts[-1].endswith(".md") and not parts[-1].startswith(".")):
                return True
    return False


def _may_hold_markdown(d: Path, configured: dict[Path, bool]) -> bool:
    """True when d holds a .md file no configured source covers, or a part of d cannot be read (unknown counts)."""
    errors: list[OSError] = []
    for root, dirs, files in os.walk(d, onerror=errors.append):
        # same filter as the indexer; configured subtrees are indexed, so they never count
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in SKIP_DIRS
                   and not _covered(Path(root) / x, configured, is_file=False)]
        if errors or any(f.endswith(".md") and not f.startswith(".")
                         and not _covered(Path(root) / f, configured, is_file=True)
                         for f in files):
            return True
    return bool(errors)


def safe_name(namespace: str) -> str:
    """Filesystem-safe, reversible folder name (UTF-8 percent-encoding; dots encoded so '.' and '..' cannot occur)."""
    return urllib.parse.quote(namespace, safe="-_").replace(".", "%2E").replace("~", "%7E")


def unsafe_name(folder: str) -> str:
    return urllib.parse.unquote(folder, errors="strict") if "%" in folder else folder


def is_namespace_folder(folder: str) -> bool:
    try:
        return safe_name(unsafe_name(folder)) == folder
    except UnicodeError:  # a name that is not valid UTF-8
        return False


def source_key(src: Path) -> str:
    """Stable and unique per source path: a short readable prefix plus a hash of the full path."""
    prefix = re.sub(r"[^A-Za-z0-9_-]+", "", src.name)[:24]
    return f"{prefix}-{hashlib.sha256(str(src).encode()).hexdigest()[:10]}"


def default_data_dir() -> Path:
    from ..config import config_dir

    return config_dir() / "memory"


def _strings(name: str, value, what: str = "a list of strings") -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"{name} must be {what}")
    return value


def load(settings: dict | None = None) -> Config:
    """The memory settings from titrate.toml (read now when settings is None). Raises ValueError for a bad value,
    and titrate.config.SettingsError when the file cannot be read."""
    if settings is None:
        from ..config import load_settings

        settings = load_settings(strict=True)
    raw = settings.get("memory", {})
    if not isinstance(raw, dict):
        raise ValueError("memory must be a table: [memory]")
    projects: dict[str, Project] = {}
    tables = raw.get("projects", {})
    if not isinstance(tables, dict) or not all(isinstance(p, dict) for p in tables.values()):
        raise ValueError("memory.projects must hold tables: [memory.projects.<name>]")
    for name, p in tables.items():
        where = f"memory.projects.{name}"
        if name.startswith("team:"):
            raise ValueError(f"{where}: names starting with team: are kept for team notes")
        exclude = _strings(f"{where}.exclude", p.get("exclude", []), "a list of non-empty glob strings")
        if not all(g.strip() for g in exclude):
            raise ValueError(f"{where}.exclude must be a list of non-empty glob strings")
        try:
            excluder = Exclude(exclude)
        except ValueError as e:  # a bad glob must name itself, not fail with a bare re.error
            raise ValueError(f"{where}.exclude: {e}") from None
        write_dir = p.get("write_dir")
        if write_dir is not None and not isinstance(write_dir, str):
            raise ValueError(f"{where}.write_dir must be a string")
        projects[name] = Project(
            name=name,
            match=_strings(f"{where}.match", p.get("match", [])),
            sources=list(dict.fromkeys(_path(s) for s in _strings(f"{where}.sources", p.get("sources", [])))),
            write_dir=_path(write_dir) if write_dir else None,
            exclude=excluder,
        )

    def number(key: str, default: float, kind=float):
        value = raw.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"memory.{key} must be a number")
        return kind(value)

    fade_days = number("fade_days", 180, int)
    if fade_days < 0:
        raise ValueError("memory.fade_days must be 0 or more")
    for key in ("data_dir", "backup_dir"):
        if key in raw and not isinstance(raw[key], str):
            raise ValueError(f"memory.{key} must be a string")
    for key, default in (("enabled", False), ("recall", True)):
        if not isinstance(raw.get(key, default), bool):
            raise ValueError(f"memory.{key} must be true or false")
    return Config(
        data_dir=_path(raw["data_dir"]) if raw.get("data_dir") else default_data_dir().resolve(),
        backup_dir=_path(raw["backup_dir"]) if raw.get("backup_dir") else None,
        projects=projects,
        enabled=raw.get("enabled", False),
        recall=raw.get("recall", True),
        min_free_gb=number("min_free_gb", 5),
        warn_free_gb=number("warn_free_gb", 15),
        snapshot_keep_days=number("snapshot_keep_days", 30, int),
        refresh_seconds=number("refresh_seconds", 30),
        backup_every_hours=number("backup_every_hours", 24),
        disk_paths=[_path(p) for p in _strings("memory.disk_paths", raw.get("disk_paths", []))],
        fade_days=fade_days,
    )
