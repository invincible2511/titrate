"""Where Titrate keeps the user's settings and its record of what it installed.

Two kinds of files live here, and uninstall treats them differently:
- user data (titrate.toml with the chosen packs and toggles): kept unless the user asks to delete it; memory notes
  are kept even then, unless deleted on their own;
- the install manifest and config backups: used to undo every change Titrate made to other tools.
"""

from __future__ import annotations

from second_brain.config import (  # noqa: F401  (the rest of Titrate takes them from here)
    SettingsError,
    _toml_value,
    backups_dir,
    config_dir,
    load_manifest,
    load_settings,
    manifest_path,
    parse_trusted,
    render_settings,
    save_manifest,
    save_settings,
    set_flag,
    settings_path,
    trusted_projects,
)

from .router import write_atomic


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
        write_atomic(path, text, newline="", private=True)
    except (ValueError, OSError) as exc:
        raise SettingsError(str(exc)) from exc


def chosen_packs() -> list[str] | None:
    """The packs picked at install, or None for every skill."""
    packs = load_settings().get("packs")
    return [str(p) for p in packs] if isinstance(packs, list) else None
