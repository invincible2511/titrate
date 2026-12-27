"""Markdown notes: front matter parsing and durable writes. The files are the master copy.

The format is stable: notes and stores written by older versions keep working.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

FIELDS = ("description", "type", "owner", "date", "supersedes", "tags")
TMP_PREFIX = ".kmcp-"  # cleanup only ever touches names with this prefix; older stores may hold some, so it stays
LIST_FIELDS = ("supersedes", "tags")


@dataclass
class Note:
    title: str
    body: str
    meta: dict[str, str] = field(default_factory=dict)

    @property
    def supersedes(self) -> list[str]:
        return split_list(self.meta.get("supersedes", ""))


def split_list(v: str) -> list[str]:
    """`a, b`, `[a, b]` or `["a, with comma", 'b']` -> items; quoted items may contain commas."""
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        v = v[1:-1]
    out = []
    for m in re.finditer(r'\s*(?:"((?:[^"\\]|\\.)*)"|\'([^\']*)\'|([^,]+))\s*(?:,|$)', v):
        if m.group(1) is not None:
            item = _json_unescape(m.group(1))
        elif m.group(2) is not None:
            item = m.group(2)
        else:
            item = m.group(3).strip()
        if item:
            out.append(item)
    return out


def _json_unescape(s: str) -> str:
    try:
        return json.loads(f'"{s}"')
    except ValueError:
        return s


def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == '"':
        return _json_unescape(v[1:-1])
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1]
    return v


def parse(text: str, fallback_title: str) -> Note:
    """Front matter is read as flat `key: value` lines; nested keys are flattened (metadata.type -> type).
    A block scalar (`key: >-` and more-indented lines) is folded into one line."""
    meta: dict[str, str] = {}
    body = text
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", text, re.S)
    if m:
        body = text[m.end():]
        lines = m.group(1).splitlines()
        i = 0
        while i < len(lines):
            line = lines[i]
            i += 1
            km = re.match(r"^(\s*)([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
            if not km or not km.group(3).strip():
                continue
            key = km.group(2).lower()
            raw = km.group(3).strip()
            if re.fullmatch(r"[>|][-+0-9]*(?:\s+#.*)?", raw):
                block = []
                while i < len(lines) and (not lines[i].strip() or _indent(lines[i]) > len(km.group(1))):
                    block.append(lines[i].strip())
                    i += 1
                raw = " ".join(b for b in block if b)
                if raw:
                    meta.setdefault(key, raw)
                continue
            meta.setdefault(key, raw if key in LIST_FIELDS else _unquote(raw))
    title = meta.get("title") or meta.get("name") or ""
    if not title:
        h = re.search(r"^#\s+(.+)$", body, re.M)
        title = h.group(1).strip() if h else fallback_title
    return Note(title=title, body=body, meta=meta)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def description(meta: dict[str, str]) -> str | None:
    return (meta.get("description") or "").strip() or None


def render(title: str, body: str, meta: dict[str, str | list[str]]) -> str:
    lines = ["---", f"title: {_yaml_str(title)}"]
    for k in FIELDS:
        v = meta.get(k)
        if not v:
            continue
        if isinstance(v, (list, tuple)):
            lines.append(f"{k}: [" + ", ".join(json.dumps(_one_line(str(x)), ensure_ascii=False) for x in v) + "]")
        else:
            lines.append(f"{k}: {_yaml_str(v)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n" + body.rstrip() + "\n"


def _one_line(v: str) -> str:
    # parse() splits front matter with str.splitlines(), which also breaks on \x85, U+2028 and other separators
    return " ".join(v.splitlines()).strip()


def _yaml_str(v: str) -> str:
    v = _one_line(v)
    return json.dumps(v, ensure_ascii=False) if re.search(r"[:#\[\]{}\"',&*!|>%@`]", v) else v


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:60].rstrip("-") or "note"


def _private_dirs(directory: Path) -> None:
    """mkdir -p giving every folder it creates mode 0700 (mkdir's own mode covers only the last); Windows ignores
    the mode, as folders there take their parent's ACL."""
    missing = []
    while not directory.is_dir() and directory.parent != directory:
        missing.append(directory)
        directory = directory.parent
    for d in reversed(missing):
        d.mkdir(mode=0o700, exist_ok=True)


def _durable_tmp(directory: Path, data: bytes | None = None, src: Path | None = None, root: Path | None = None) -> Path:
    """A fully fsynced hidden temp file in `directory`, uniquely named so threads and processes never share one.
    With `root`, folders are created only below it, never the root itself (an unmounted target must fail)."""
    if root is not None and not root.is_dir():
        raise FileNotFoundError(f"{root} does not exist (not mounted?)")
    if root is None:
        directory.mkdir(parents=True, exist_ok=True)
    else:
        _private_dirs(directory)   # below a backup root: folders of copies of the notes
    fd, name = tempfile.mkstemp(dir=directory, prefix=TMP_PREFIX, suffix=".tmp")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            if src is not None:
                with open(src, "rb") as s:
                    shutil.copyfileobj(s, f)
            else:
                f.write(data or b"")
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


def create_new(write_dir: Path, title: str, text: str, today: dt.date | None = None, root: Path | None = None,
               check: Callable[[Path], None] | None = None) -> Path:
    """Append-only: a new file under a fresh name, never replacing an existing one, all or nothing.
    With `root`, that folder must already exist (a configured folder on an absent mount must fail).
    `check(path)` may raise to refuse a candidate name; nothing is left behind."""
    base = f"{(today or dt.date.today()).isoformat()}-{slug(title)}"
    if check:
        check(write_dir / f"{base}.md")
    tmp = _durable_tmp(write_dir, text.encode("utf-8"), root=root)
    try:
        n = 1
        while True:
            path = write_dir / (f"{base}.md" if n == 1 else f"{base}-{n}.md")
            if check and n > 1:
                check(path)
            if _claim(tmp, path):
                break
            n += 1
    finally:
        _drop(tmp)
    fsync_dir(write_dir)
    return path


def copy_new(data: bytes, dst: Path, mtime_ns: int) -> bool:
    """Write data to dst keeping the given mtime, only if no file has that name; False when one does."""
    tmp = _durable_tmp(dst.parent, data)
    try:
        os.utime(tmp, ns=(mtime_ns, mtime_ns))
        claimed = _claim(tmp, dst)
    finally:
        _drop(tmp)
    if claimed:
        fsync_dir(dst.parent)
    return claimed


def _drop(tmp: Path) -> None:
    # the note may already be saved under its own name: a scanner holding the temp file open (Windows) must not turn
    # that into an error and a second copy on retry; the startup sweep removes the leftover
    with contextlib.suppress(OSError):
        tmp.unlink(missing_ok=True)


def _claim(tmp: Path, path: Path) -> bool:
    """Give tmp's content the name path unless a file already has it, all or nothing."""
    try:
        os.link(tmp, path)  # unlike rename, fails when the name exists
        return True
    except FileExistsError:
        return False
    except OSError:
        pass
    # filesystem without hard links: claim the name exclusively, then swap the content in atomically
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
    except FileExistsError:
        return False
    try:
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            if path.stat().st_size == 0:
                path.unlink()  # drop our empty placeholder: all or nothing
        raise
    return True


def fsync_dir(d: Path) -> None:
    try:
        fd = os.open(d, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass  # some filesystems (DrvFs, SMB) reject directory fsync
    finally:
        os.close(fd)


def copy_durable(src: Path, dst: Path, root: Path | None = None) -> None:
    """Copy keeping the source mtime; readers of dst see the old copy or the new one, never half of one."""
    st = src.stat()
    tmp = _durable_tmp(dst.parent, src=src, root=root)
    try:
        os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns))
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    fsync_dir(dst.parent)
