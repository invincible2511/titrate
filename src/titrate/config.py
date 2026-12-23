"""Where Titrate keeps the user's settings and its record of what it installed.

Two kinds of files live here, and uninstall treats them differently:
- user data (titrate.toml with the chosen packs and toggles): kept unless the user asks to delete everything;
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


def render_settings(settings: dict) -> str:
    """Flat TOML for the settings: strings, numbers, booleans and lists of those. Raises SettingsError otherwise."""
    lines = ["# Titrate settings. Read by the router hook and the MCP server.", ""]
    for key, value in settings.items():
        name = key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else _toml_string(key)
        lines.append(f"{name} = {_toml_value(value)}")
    return chr(10).join(lines) + chr(10)


def save_settings(settings: dict) -> None:
    text = render_settings(settings)
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, text)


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


def chosen_packs() -> list[str] | None:
    """The packs picked at install, or None for every skill."""
    packs = load_settings().get("packs")
    return [str(p) for p in packs] if isinstance(packs, list) else None
