"""Map a working directory to a namespace: configured project, else git remote, else path."""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from pathlib import Path

from .settings import GLOBAL, Config


def remote_key(url: str) -> str:
    """git@host:owner/repo.git, https://user@host/owner/repo -> host/owner/repo (lowercase host, no credentials)."""
    u = url.strip()
    scheme = re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I)
    if scheme:
        u = re.sub(r"^[^@/]+@", "", u[scheme.end():])
        host, _, path = u.partition("/")
        host = host.split(":")[0]
    else:
        u = re.sub(r"^[^@/]+@", "", u)
        host, _, path = u.partition(":") if ":" in u.split("/")[0] else u.partition("/")
    path = re.sub(r"\.git/?$", "", path.strip("/")).strip("/")
    return host.lower() + ("/" + path if path else "")


def _git(cwd: Path, *args: str) -> str | None:
    try:
        # no stdin: under a stdio MCP server it is the protocol pipe, and on Windows a child that inherits a pipe
        # another thread is reading from blocks until that read ends
        out = subprocess.run(["git", "-C", str(cwd), *args], stdin=subprocess.DEVNULL, capture_output=True,
                             text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else None


def project_dir(directory: str | Path) -> Path:
    """A session's working directory: must be absolute and exist, so it never resolves against the server's cwd."""
    p = Path(directory).expanduser()
    if not p.is_absolute():
        raise ValueError(f"project_dir must be an absolute path, got {str(directory)!r}")
    p = p.resolve()
    if not p.is_dir():
        raise ValueError(f"project_dir {str(p)!r} is not an existing directory")
    return p


def project_key(directory: str | Path) -> str:
    d = project_dir(directory)
    url = _git(d, "config", "--get", "remote.origin.url")
    key = remote_key(url) if url else ""
    # a usable remote names host and repo; anything else (".", "..", "global", a bare host) falls back to the path
    if re.fullmatch(r"[\w.-]*\w[\w.-]*(/[\w.-]*\w[\w.-]*)+", key):
        return key
    top = _git(d, "rev-parse", "--show-toplevel")
    return "path:" + str(Path(top).resolve() if top else d)


def _literal_len(pattern: str) -> int:
    return len(re.sub(r"[*?\[\]]", "", pattern))


def resolve(cfg: Config, directory: str | Path | None) -> str:
    """Namespace for a session's working directory; None means global only.

    The most specific configured match wins: exact remote key, then the longest `path:` prefix, then the glob with
    the most literal characters. Two projects tying for best is a config error, never a silent pick.
    """
    if not directory:
        return GLOBAL
    d = project_dir(directory)
    key = project_key(d)
    scored: dict[str, tuple[int, int]] = {}
    for p in cfg.projects.values():
        if p.name == GLOBAL:
            continue
        for pat in p.match:
            score = None
            if pat.startswith("path:"):
                base = Path(os.path.expandvars(pat[5:])).expanduser()
                if not base.is_absolute():
                    continue  # never resolved against the server's own working directory
                base = base.resolve()
                if d == base or base in d.parents:
                    score = (2, len(str(base)))
            elif pat == key:
                score = (3, len(pat))
            elif fnmatch.fnmatchcase(key, pat):
                score = (1, _literal_len(pat))
            if score and score > scored.get(p.name, (0, 0)):
                scored[p.name] = score
    if not scored:
        return key
    best = max(scored.values())
    winners = sorted(n for n, s in scored.items() if s == best)
    if len(winners) > 1:
        raise ValueError(f"config error: projects {winners} match {str(d)!r} equally; make one match more specific")
    return winners[0]


def visible(cfg: Config, directory: str | Path | None, extra: list[str] | None = None) -> list[str]:
    ns = resolve(cfg, directory)
    out = [GLOBAL] if ns == GLOBAL else [ns, GLOBAL]
    for e in extra or []:
        if e not in out:
            out.append(e)
    return out
