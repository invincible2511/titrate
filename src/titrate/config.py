"""Where Titrate keeps the user's settings and its record of what it installed.

Two kinds of files live here, and uninstall treats them differently:
- user data (titrate.toml with the chosen packs and toggles): kept unless the user asks to delete it; memory notes
  are kept even then, unless deleted on their own;
- the install manifest and config backups: used to undo every change Titrate made to other tools.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path

from .router import write_atomic


class SettingsError(Exception):
    """titrate.toml exists but cannot be read, so Titrate will not overwrite it."""


def config_dir() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "titrate"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "titrate"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "titrate"


def settings_path() -> Path:
    return config_dir() / "titrate.toml"


def manifest_path() -> Path:
    return config_dir() / "installed.json"


def backups_dir() -> Path:
    return config_dir() / "backups"


def load_settings(strict: bool = False) -> dict:
    """The user's settings. A missing file is empty; a broken one is empty too, or SettingsError when strict."""
    path = settings_path()
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        if strict:
            raise SettingsError(f"{path} could not be read ({exc}); fix or remove it, then try again") from exc
        return {}


def _toml_string(text: str) -> str:
    out = []
    for ch in text:
        if ch in ('"', "\\"):
            out.append("\\" + ch)
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(ch)   # TOML files are UTF-8, so every other character is written as itself
    return '"' + "".join(out) + '"'


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return _toml_string(value)
    if isinstance(value, list) and all(isinstance(v, (str, int, float, bool)) for v in value):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    raise SettingsError(f"cannot save a setting of type {type(value).__name__}")


def _toml_key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else _toml_string(key)


def _render_table(lines: list[str], table: dict, path: list[str]) -> None:
    plain = {k: v for k, v in table.items() if not isinstance(v, dict)}
    tables = {k: v for k, v in table.items() if isinstance(v, dict)}
    if path and (plain or not tables):   # a table holding only tables is implied by theirs
        lines += [""] if lines[-1] else []
        lines.append("[" + ".".join(map(_toml_key, path)) + "]")
    lines += [f"{_toml_key(k)} = {_toml_value(v)}" for k, v in plain.items()]
    for key, value in tables.items():
        _render_table(lines, value, [*path, key])


def render_settings(settings: dict) -> str:
    """TOML for the settings: strings, numbers, booleans, lists of those, and tables of all these (such as
    [memory]). Raises SettingsError otherwise."""
    lines = ["# Titrate settings. Read by the router hook and the MCP server.", ""]
    _render_table(lines, settings, [])
    return chr(10).join(lines) + chr(10)


def save_settings(settings: dict) -> None:
    text = render_settings(settings)
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, text)


def set_flag(text: str | None, table: str, key: str, on: bool | int) -> str:
    """titrate.toml with <table>.<key> set to true, false or a whole number and every other byte kept, comments and line endings
    included. Raises ValueError when that cannot be done safely, such as a table set with dotted keys or an inline
    table."""
    value = _toml_value(on)
    if not text:
        return render_settings({table: {key: on}})
    table_re = re.compile(rf"\s*\[\s*{table}\s*\]\s*(#.*)?")
    line_re = re.compile(rf"(\s*{key}\s*=\s*)(true|false|\d+)(\s*(?:#.*)?)")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if table_re.fullmatch(line.rstrip("\r\n"))), None)
    if start is None:
        new = text + ("" if text.endswith("\n") else nl) + f"{nl}[{table}]{nl}{key} = {value}{nl}"
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        hit = next((i for i in range(start + 1, end) if line_re.fullmatch(lines[i].rstrip("\r\n"))), None)
        if hit is None:
            if not lines[start].endswith("\n"):
                lines[start] += nl
            lines.insert(start + 1, f"{key} = {value}{nl}")
        else:
            body = lines[hit].rstrip("\r\n")
            m = line_re.fullmatch(body)
            lines[hit] = m[1] + value + m[3] + lines[hit][len(body):]
        new = "".join(lines)
    old = tomllib.loads(text)
    expected = {**old, table: {**old.get(table, {}), key: on}}
    try:
        same = tomllib.loads(new) == expected
    except tomllib.TOMLDecodeError:
        same = False
    if not same:
        raise ValueError(f"could not change only the {key} line; edit it by hand: {key} = {value} under [{table}]")
    return new


def change(table: str, key: str, value: bool | int) -> None:
    """Set one value in the user's settings and keep everything else in the file. Raises SettingsError when it cannot."""
    path = settings_path()
    now = load_settings(strict=True).get(table, {})
    if not isinstance(now, dict):
        raise SettingsError(f"{table} must be a table: [{table}]")
    if key in now and now[key] == value and type(now[key]) is type(value):
        return
    try:
        text = set_flag(path.read_bytes().decode("utf-8") if path.exists() else None, table, key, value)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, text, newline="")
    except (ValueError, OSError) as exc:
        raise SettingsError(str(exc)) from exc


def load_manifest() -> dict:
    try:
        data = json.loads(manifest_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"changes": []}
    changes = data.get("changes") if isinstance(data, dict) else None
    return {"changes": [c for c in changes if isinstance(c, dict)] if isinstance(changes, list) else []}


def save_manifest(manifest: dict) -> None:
    path = manifest_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps(manifest, indent=2))


def parse_trusted(value) -> tuple[list[Path], list[str]]:
    """(the folders of trusted_projects, a problem for each entry dropped). An entry must be an absolute folder and
    not a drive or file system root, which would trust every folder; a network share's root (//nas/team) may be."""
    if value is None:
        return [], []
    if not isinstance(value, list):
        return [], ["trusted_projects must be a list of folders"]
    folders, problems = [], []
    for v in value[:256]:
        p = Path(os.path.expanduser(v)) if isinstance(v, str) and v and v.isprintable() else None
        if p is None or not p.is_absolute():
            problems.append(f"trusted_projects: {v!r} is not an absolute folder")
        elif p.parent == p and not p.drive.startswith("\\\\"):
            problems.append(f"trusted_projects: {v!r} is a drive or file system root")
        else:
            folders.append(p)
    return folders, problems


def trusted_projects() -> tuple[list[Path], list[str]]:
    """Folders from the user's own settings whose project files Titrate uses without checking who owns them, as
    git's safe.directory does: a share or a WSL folder seen from Windows, where the owner cannot be confirmed. A
    project file can never add one."""
    return parse_trusted(load_settings().get("trusted_projects"))


def chosen_packs() -> list[str] | None:
    """The packs picked at install, or None for every skill."""
    packs = load_settings().get("packs")
    return [str(p) for p in packs] if isinstance(packs, list) else None
