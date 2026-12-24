"""`titrate memory`: turn memory on or off, check it, rebuild, back up, drill, read, review and import notes."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import tomllib

from ..config import SettingsError, load_settings, render_settings, settings_path
from ..router import display_path, write_atomic
from . import namespaces as nsmod
from .settings import Config, MemoryOff, load
from .store import DiskFullError, LockedError, Store, drill, exposed, file_lock

OFF = "memory is off; turn it on with: titrate memory on"
READ_TEXT_LIMIT = 1_000_000
LIST_LIMIT = 200
SEARCH_LIMIT = 50


def _fail(message: str, code: int = 1) -> int:
    print(f"titrate: {message}", file=sys.stderr)
    return code


def _config(need_on: bool = True) -> Config:
    """Raises MemoryOff, SettingsError or ValueError; the callers turn those into one line for the user."""
    cfg = load()
    if need_on and not cfg.enabled:
        raise MemoryOff(OFF)
    return cfg


def _bad_settings(exc: Exception) -> str:
    return f"bad memory settings in {settings_path()}: {exc}"


def run(args: argparse.Namespace) -> int:
    action = args.memory_command
    if action in ("on", "off"):
        return turn(action == "on")
    if action == "recall":
        return recall(args.state == "on")
    if action == "read":
        return read(args)
    try:
        cfg = _config(need_on=action != "where")
    except MemoryOff as exc:
        return _fail(str(exc))
    except (SettingsError, ValueError) as exc:
        return _fail(_bad_settings(exc), 2)
    try:
        if action == "where":
            d = os.path.abspath(args.dir)
            out = {"key": nsmod.project_key(d), "namespace": nsmod.resolve(cfg, d), "visible": nsmod.visible(cfg, d)}
            print(json.dumps(out))
            return 0
        if action == "import":
            return import_(cfg, args.path)
        if action == "review":
            return review(cfg, args)
        if action == "drill":  # never opens the live index
            out = drill(cfg)
        else:
            out = _with_store(cfg, action)
    except (LockedError, DiskFullError, RuntimeError, ValueError, OSError) as exc:
        return _fail(str(exc))
    print(json.dumps(out, indent=2))
    return 0 if out.get("ok", True) else 1


def _with_store(cfg: Config, action: str) -> dict:
    try:
        store = Store(cfg)
    except LockedError:
        if action == "rebuild":
            raise
        store = Store(cfg, take_lock=False)  # a server is running: read its index as it stands, read only
    try:
        if action == "rebuild":
            return store.rebuild()
        if action == "backup":
            with file_lock(cfg.data_dir / "backup.lock") as mine:
                if not mine:
                    raise RuntimeError("another Titrate is backing up these notes right now; try again when it is done")
                return store.backup()
        store.refresh(force=True)
        free, warnings = store.disk_check()
        warnings += [w for w in [exposed(cfg.data_dir)] if w]
        return {"read_only": not store.locked, "counts": store.counts(), "free_gb": round(free, 1),
                "warnings": warnings, "recovered": store.recovered, **store.health()}
    finally:
        store.close()


_TABLE = re.compile(r"\s*\[\s*memory\s*\]\s*(#.*)?")


def set_flag(text: str | None, key: str, on: bool) -> str:
    """titrate.toml with memory.<key> set to true or false and every other byte kept, comments and line endings
    included. Raises ValueError when that cannot be done safely, such as memory set with dotted keys or an inline
    table."""
    value = "true" if on else "false"
    if not text:
        return render_settings({"memory": {key: on}})
    line_re = re.compile(rf"(\s*{key}\s*=\s*)(true|false)(\s*(?:#.*)?)")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if _TABLE.fullmatch(line.rstrip("\r\n"))), None)
    if start is None:
        new = text + ("" if text.endswith("\n") else nl) + f"{nl}[memory]{nl}{key} = {value}{nl}"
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
    expected = {**old, "memory": {**old.get("memory", {}), key: on}}
    try:
        same = tomllib.loads(new) == expected
    except tomllib.TOMLDecodeError:
        same = False
    if not same:
        raise ValueError(f"could not change only the {key} line; edit it by hand: {key} = {value} under [memory]")
    return new


def turn(on: bool) -> int:
    path = settings_path()
    try:
        settings = load_settings(strict=True)
        memory = settings.get("memory", {})
        if not isinstance(memory, dict):
            raise ValueError("memory must be a table: [memory]")
        wanted = {**settings, "memory": {**memory, "enabled": on}}
        cfg = load(wanted) if on else None  # turning off must work even when other memory settings are wrong
        if memory.get("enabled", False) is not on:
            text = path.read_bytes().decode("utf-8") if path.exists() else None
            try:
                new = set_flag(text, "enabled", on)
            except ValueError as exc:
                return _fail(f"{path}: {exc}", 2)
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, new, newline="")
        elif not on:
            print("Memory is already off.")
            return 0
    except (SettingsError, ValueError, OSError) as exc:
        return _fail(_bad_settings(exc), 2)
    if not on:
        with contextlib.suppress(Exception):
            cfg = load(wanted)
        where = display_path(cfg.data_dir) if cfg else "their folder"
        print(f"Memory is off. Your notes stay in {where}; turn it back on with: titrate memory on")
        return 0
    count = None
    try:
        store = Store(cfg)
        try:
            store.refresh(force=True)
            count = sum(store.counts().values())
        finally:
            store.close()
    except LockedError:
        pass  # a running server keeps the index
    except Exception as exc:
        print(f"titrate: memory is on, but its folder could not be opened: {exc}", file=sys.stderr)
    print(f"Memory is on: {'' if count is None else f'{count} notes '}in {display_path(cfg.data_dir)}.")
    print("Notes are Markdown files on this machine; nothing is sent anywhere.")
    print("To bring notes from knowledge-mcp: titrate memory import <its data folder>")
    if cfg.recall:
        print("The Claude Code hook now points to notes that match a prompt; to stop it: titrate memory recall off")
    return 0


def recall(on: bool) -> int:
    """Note pointers in the Claude Code hook, changing only the recall line like turn does with enabled."""
    path = settings_path()
    try:
        memory = load_settings(strict=True).get("memory", {})
        if not isinstance(memory, dict):
            raise ValueError("memory must be a table: [memory]")
        if memory.get("recall", True) is not on:
            text = path.read_bytes().decode("utf-8") if path.exists() else None
            try:
                new = set_flag(text, "recall", on)
            except ValueError as exc:
                return _fail(f"{path}: {exc}", 2)
            path.parent.mkdir(parents=True, exist_ok=True)
            write_atomic(path, new, newline="")
    except (SettingsError, ValueError, OSError) as exc:
        return _fail(_bad_settings(exc), 2)
    if not on:
        print("Recall is off: the Claude Code hook no longer points to your notes. Back on with: titrate memory recall on")
    elif memory.get("enabled") is not True:
        print("Recall is on; it starts when memory does: titrate memory on")
    else:
        print("Recall is on: the Claude Code hook points to at most 3 notes that clearly match a prompt.")
    return 0


def import_(cfg: Config, path: str) -> int:
    from .api import import_notes

    out = import_notes(cfg, path)
    print(f"Imported from {display_path(out['source'])} into {display_path(cfg.data_dir)}")
    print(f"  copied        {out['copied']}")
    print(f"  already here  {out['unchanged']}")
    if out["conflicts"]:
        print(f"  not copied, a different note already has the name: {len(out['conflicts'])}")
        print("".join(f"    {c}\n" for c in out["conflicts"]), end="")
    for s in out["skipped"]:
        print(f"  skipped {s}")
    if out["unmatched"]:
        print(f"  no folder maps to these namespaces yet, so search will not find their notes: "
              f"{', '.join(out['unmatched'])}")
        print(f"  copy their [projects.<name>] tables from knowledge-mcp's config.toml into {display_path(settings_path())}"
              " as [memory.projects.<name>]")
    indexed = out["indexed"]
    if "error" in indexed:
        print(f"Index not updated now ({indexed['error']}); it catches up the next time memory opens.")
    else:
        print(f"Index: {indexed.get('added', 0)} added, {indexed.get('changed', 0)} changed")
    return 1 if out["conflicts"] or out["skipped"] else 0


def review(cfg: Config, a: argparse.Namespace) -> int:
    """Read only: the index as it stands (never locked, refreshed or swept) and usage. Exit 0 whatever it finds."""
    from ..router import cache_dir
    from . import review as rv

    days = a.days or cfg.fade_days or 180
    notes, warnings = [], []
    try:
        if not cfg.db_path.exists():
            warnings.append("the index is not built yet: titrate memory check")
        store = Store(cfg, take_lock=False)
        try:
            with store._mu:
                notes = rv.read_notes(store.db)
        finally:
            store.close()
    except Exception as e:
        warnings.append(f"index unreadable ({type(e).__name__}: {e}); try: titrate memory check")
    out = rv.review(cfg, notes, rv.snapshot(cfg, cache_dir()), days)
    out["warnings"] = warnings + out["warnings"]
    print(json.dumps(out, indent=2) if a.json else rv.render(out))
    return 0


def _read_error(message: str) -> int:
    print(json.dumps({"ok": False, "error": message}))
    return 1


def read(a: argparse.Namespace) -> int:
    """One JSON object on stdout, errors included. Refreshes the index first unless another process holds the store,
    then reads it as it stands, so it works beside a running server."""
    store = None
    try:
        try:
            cfg = _config()
        except MemoryOff:
            raise
        except Exception as e:
            raise RuntimeError(f"bad settings: {e}") from e
        if getattr(a, "limit", 0) < 0 or getattr(a, "offset", 0) < 0:
            return _read_error("limit and offset must be non-negative")
        if a.op == "search" and sum(not ch.isspace() for ch in a.q) < 2:
            return _read_error("query too short")
        try:
            store = Store(cfg)
            store._safe_refresh(force=True)  # notes added or edited by hand since
        except LockedError:
            if not cfg.db_path.exists():
                return _read_error(f"index missing: {cfg.db_path}; build it with: titrate memory rebuild")
            store = Store(cfg, take_lock=False)
        if a.op == "meta":
            counts = store.counts(None)
            out = {"namespaces": counts, "types": store.types(None), "total": sum(counts.values())}
        else:
            namespaces = a.ns or list(store.counts(None))
            if a.op == "list":
                out = {**store.list(namespaces, a.type, a.limit, a.offset, a.superseded),
                       "limit": max(1, min(int(a.limit), LIST_LIMIT))}
            elif a.op == "search":
                out = {"items": store.search(a.q, namespaces, a.limit, a.type, a.superseded, with_modified=True),
                       "limit": max(1, min(int(a.limit), SEARCH_LIMIT))}
            else:
                note = store.get(a.id, namespaces, max_chars=READ_TEXT_LIMIT, with_modified=True)
                text = note["text"]
                truncated = len(text) > READ_TEXT_LIMIT
                out = {"note": {**note, "text": text[:READ_TEXT_LIMIT]} if truncated else note,
                       "truncated": truncated}
                with contextlib.suppress(Exception):   # an open, like memory_get's; never fails the read
                    from .usage import record

                    record(cfg, "opened", [note["id"]])
        print(json.dumps({"ok": True, **out}))
        return 0
    except Exception as e:
        return _read_error(str(e).strip() or type(e).__name__)
    finally:
        if store is not None:
            with contextlib.suppress(Exception):
                store.close()
