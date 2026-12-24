"""Map a working directory to a namespace: configured project, else git remote, else path."""

from __future__ import annotations

import fnmatch
import functools
import os
import re
import stat
from pathlib import Path

from . import team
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
    import subprocess  # here, so the hook's local_key path never loads it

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


def _key(url: str | None, top: str | Path | None, d: Path) -> str:
    key = remote_key(url) if url else ""
    # a usable remote names host and repo; anything else (".", "..", "global", a bare host) falls back to the path
    if re.fullmatch(r"[\w.-]*\w[\w.-]*(/[\w.-]*\w[\w.-]*)+", key):
        return key
    return "path:" + str(Path(top).resolve() if top else d)


def project_key(directory: str | Path) -> str:
    d = project_dir(directory)
    key = _key(_git(d, "config", "--get", "remote.origin.url"), None, d)
    return key if not key.startswith("path:") else _key(None, _git(d, "rev-parse", "--show-toplevel"), d)


_SECTION = re.compile(r'\[\s*([A-Za-z0-9-]+)(?:\s+"([^"\\]*)")?\s*\]\s*(?:[#;].*)?')
_ENTRY = re.compile(r'([A-Za-z][A-Za-z0-9-]*)\s*(?:=\s*([^\s"\\#;]*)\s*)?(?:[#;].*)?')
# variables that move the repository or add config; others, such as GIT_EDITOR, change nothing here
_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT",
             "GIT_CEILING_DIRECTORIES", "GIT_DISCOVERY_ACROSS_FILESYSTEM")
MAX_GIT_FILE = 64 * 1024


def _small_text(path: Path) -> str | None:
    """A regular file of at most 64 KB as text; None for anything else (a FIFO, a device, a huge file)."""
    try:
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_GIT_FILE:
            return None
        with open(path, "rb") as f:
            data = f.read(MAX_GIT_FILE + 1)
        return data.decode("utf-8") if len(data) <= MAX_GIT_FILE else None
    except (OSError, UnicodeDecodeError):
        return None


@functools.cache
def _windows_api():
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD,
                                             ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_void_p,
                                             ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                           ctypes.POINTER(wintypes.DWORD)]
    advapi.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    advapi.IsWellKnownSid.argtypes = [ctypes.c_void_p, ctypes.c_int]
    advapi.CheckTokenMembership.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL)]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    return ctypes, wintypes, advapi, kernel


def _windows_owner_is_me(path: Path) -> bool:
    ctypes, _, advapi, kernel = _windows_api()
    owner, sd = ctypes.c_void_p(), ctypes.c_void_p()
    # SE_FILE_OBJECT = 1, OWNER_SECURITY_INFORMATION = 1
    if advapi.GetNamedSecurityInfoW(str(path), 1, 1, ctypes.byref(owner), None, None, None, ctypes.byref(sd)):
        return False
    try:
        return bool(owner) and _windows_sid_is_me(owner)   # FAT, exFAT and some network shares record no owner
    finally:
        kernel.LocalFree(sd)   # owner points into sd


def _windows_sid_is_me(sid) -> bool:
    """The SID is this user's, or the Administrators group while this process runs elevated, as Git for Windows
    decides: an elevated session (a CI runner, an admin shell) creates files owned by Administrators."""
    ctypes, wintypes, advapi, kernel = _windows_api()
    token = wintypes.HANDLE()
    try:
        if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
            return False
        size = wintypes.DWORD()
        advapi.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))  # TokenUser: asks for the size
        buf = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 1, buf, size, ctypes.byref(size)):
            return False
        me = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]  # TOKEN_USER starts with the user's SID pointer
        if advapi.EqualSid(sid, me):
            return True
    finally:
        if token:
            kernel.CloseHandle(token)
    member = wintypes.BOOL()
    # WinBuiltinAdministratorsSid = 26; a filtered (not elevated) token holds the group deny-only, so not a member
    return bool(advapi.IsWellKnownSid(sid, 26) and advapi.CheckTokenMembership(None, sid, ctypes.byref(member))
                and member.value)


def _owner_is_me(path: Path) -> bool:
    if os.name == "nt":
        return _windows_owner_is_me(path)
    return os.stat(path).st_uid == os.getuid()


def _owned(*paths: Path) -> bool:
    """Every path is owned by this user (on Windows also by Administrators while elevated), as git's safe.directory
    check wants; git itself accepts a few more cases (safe.directory), which then go to git."""
    try:
        return all(_owner_is_me(p) for p in paths)
    except (OSError, AttributeError, ValueError):
        return False


def _gitdir(dot: Path) -> tuple[Path, Path] | None:
    """(gitdir, commondir) of a .git folder or of a worktree's or submodule's .git file; None when unsure."""
    if dot.is_dir():
        gitdir = dot
    else:
        text = _small_text(dot)
        m = re.fullmatch(r"gitdir: *(\S[^\r\n]*?) *\r?\n?", text or "")
        if not m:
            return None
        gitdir = (dot.parent / m[1]).resolve()
    if not (gitdir / "HEAD").is_file() or (gitdir / "config.worktree").exists():
        return None
    common = gitdir
    if (gitdir / "commondir").exists():
        text = _small_text(gitdir / "commondir")
        if not text or not text.strip():
            return None
        common = (gitdir / text.strip()).resolve()
    return gitdir, common


def _origin(text: str) -> tuple[str | None, str | None] | None:
    """(remote.origin.url, core.worktree) from a config file; None when it holds includes, a continued line, a bare
    setting, or a [core] or [remote "origin"] line this small reader cannot parse."""
    url = worktree = section = None
    for line in map(str.strip, text.splitlines()):
        if not line or line[0] in "#;":
            continue
        if line.endswith("\\"):
            return None
        if line.startswith("["):
            m = _SECTION.fullmatch(line)
            if not m or m[1].lower() in ("include", "includeif"):
                return None
            section = (m[1].lower(), m[2])
            continue
        if section not in (("core", None), ("remote", "origin")):
            continue  # other values (user names with spaces, quoted aliases) cannot change the answer
        m = _ENTRY.fullmatch(line)
        if not m:
            return None
        key = m[1].lower()
        if section == ("core", None) and key == "bare" and m[2] != "false":
            return None
        if section == ("core", None) and key == "worktree":
            worktree = m[2]  # a submodule's points back at its folder
        if section == ("remote", "origin") and key == "url":
            if not m[2]:
                return None
            url = m[2]  # git config --get gives the last one
    return url, worktree


def local_key(d: Path) -> str | None:
    """project_key read from the repository's own files, without running git (about 80 ms a call on Windows); None
    whenever git could answer differently (git variables, includes, quoting, a folder another user owns, a .git
    at the home folder or a drive root), so the caller asks git instead.

    The walk up stops at the home folder, a drive or file system root, where git stops too or where anyone may
    have planted a .git folder; with no .git found by then, git would not use one above either."""
    if any(os.environ.get(k) for k in _GIT_VARS):
        return None
    home = Path.home().resolve()
    for top in (d, *d.parents):
        dot = top / ".git"
        boundary = top == home or top.parent == top or os.path.ismount(top)
        if os.path.lexists(dot):
            if boundary:
                return None
            dirs = _gitdir(dot)
            if dirs is None or not _owned(top, dot, *dirs):
                return None
            text = _small_text(dirs[1] / "config")
            found = _origin(text) if text is not None else None
            if found is None or (found[1] is not None and (dirs[1] / found[1]).resolve() != top):
                return None
            return _key(found[0], top, d)
        if boundary:
            break
    return "path:" + str(d)


def _literal_len(pattern: str) -> int:
    return len(re.sub(r"[*?\[\]]", "", pattern))


def resolve(cfg: Config, directory: str | Path | None, key: str | None = None) -> str:
    """Namespace for a session's working directory; None means global only.

    The most specific configured match wins: exact remote key, then the longest `path:` prefix, then the glob with
    the most literal characters. Two projects tying for best is a config error, never a silent pick.
    """
    if not directory:
        return GLOBAL
    d = project_dir(directory)
    key = key or project_key(d)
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


def scope(cfg: Config, directory: str | Path | None, extra: list[str] | None = None,
          key: str | None = None) -> tuple[list[str], team.Team | None]:
    """(the namespaces a session in directory sees, the team notes its project declares)."""
    out, shared = [GLOBAL], None
    if directory:
        d = project_dir(directory)
        key = key or project_key(d)
        ns = resolve(cfg, d, key)
        out = [GLOBAL] if ns == GLOBAL else [ns, GLOBAL]
        # only the project file is read here: the hook calls this, and a refresh checks the folder before indexing
        shared = team.find(d, check=False)
        if shared:
            out.insert(1, shared.namespace)
    for e in extra or []:
        if e not in out:
            out.append(e)
    return out, shared


def visible(cfg: Config, directory: str | Path | None, extra: list[str] | None = None,
            key: str | None = None) -> list[str]:
    return scope(cfg, directory, extra, key)[0]
