"""Indicator: what Titrate costs your AI tools, which tools it found, and where it is connected.

Read only: it never writes the router cache or any tool's settings. Tool and connection detection is a best-effort
look at the usual settings locations, not a guarantee.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path

from .router import cache_dir, display_path, printable, which
from .skills import content_root, discover, terse_forms

CHARS_PER_TOKEN = 4
HOOK_POINTER_TOKENS = 40   # one "[skills] name: summary. Read <path>" line, only on requests that need a skill
# a typical note pointer: a project note (their ids are the longest) with a 24-character title
MEMORY_SAMPLE = ("github%2Ecom%2Fyou%2Fapp:github2Ecom2Fyou2Fapp-227701d59d/kafka-client-version.md",
                 "Pin Kafka clients to 3.7", "2026-01-01")
MAX_CONFIG_BYTES = 5 * 1024 * 1024


def app_config_dir(home: Path) -> Path:
    """Where desktop apps keep settings: AppData/Roaming, Library/Application Support or ~/.config."""
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    if sys.platform == "darwin":
        return home / "Library" / "Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")


def tool_locations(home: Path) -> list[tuple[str, list[str], list[Path]]]:
    """(tool, commands on PATH, settings folders) for the AI tools Titrate knows about."""
    from .install import codex_dir

    app = app_config_dir(home)
    return [
        ("Claude Code", ["claude"], [home / ".claude"]),
        ("Claude Desktop", [], [app / "Claude"]),
        ("OpenCode", ["opencode"], [home / ".config" / "opencode", app / "opencode"]),
        ("Codex", ["codex"], [codex_dir(home)]),
        ("Cursor", ["cursor"], [home / ".cursor"]),
        ("VS Code", ["code"], [app / "Code" / "User"]),
        ("Windsurf", ["windsurf"], [home / ".codeium" / "windsurf"]),
        ("Gemini CLI", ["gemini"], [home / ".gemini"]),
    ]


def connection_files(home: Path) -> dict[str, tuple[str, list[Path]]]:
    """Where a Titrate hook or MCP entry may be configured: the same places `titrate install` writes to."""
    from .install import claude_dir, codex_dir, mcp_targets

    claude = [claude_dir(home) / "settings.json", claude_dir(home) / "settings.local.json"]
    found = {"Claude Code hook": ("hook", claude), "Claude Code compaction hook": ("hook:precompact", claude),
             "Claude Code guard hook": ("hook:guard", claude),
             "Claude Code coord hooks": ("hook:coord", claude),
             "Claude Code gate hooks": ("hook:gate", claude),
             "Claude Code MCP": ("mcp", [home / ".claude.json"]),
             "Claude Code plugin": ("plugin", [claude_dir(home) / "settings.json"])}
    for target in mcp_targets(home, "titrate"):
        found[f"{target['tool']} MCP"] = ("mcp", [target["file"], *([target["unless"]] if target.get("unless") else [])])
    found["Codex MCP"] = ("mcp-toml", [codex_dir(home) / "config.toml"])
    return found


def tokens(text: str) -> int:
    return -(-len(text) // CHARS_PER_TOKEN)


def compact_tokens() -> int:
    """What the compaction hook adds to each compaction: its instructions and a few facts."""
    from .hooks import KEEP

    return tokens(KEEP) + 20


def listing_tokens(skills, forms: dict[str, str] | None = None) -> int:
    """What a tool pays every session when it lists every skill's name and description up front.

    With `forms`, a skill's terse form replaces its description where it has one.
    """
    forms = forms or {}
    return sum(tokens(f"- {s.name}: {forms.get(s.name, s.description)}") for s in skills)


def mcp_tokens(memory: bool = False, ladder: bool = False, coord: bool = False) -> int | None:
    """Standing cost of the MCP tool definitions, with the memory and coord tools when they are on, or None when the MCP
    extra is missing or cannot load.

    The server is built around an empty catalog and no store, so measuring loads no skills and opens no notes.
    """
    try:
        import asyncio

        from .mcp_server import build_server

        server = build_server(catalog=object(), memory=object() if memory else None, ladder=ladder,
                              coord=coord)
        tools = asyncio.run(server.list_tools())
    except Exception:   # the extra is missing or cannot load; doctor reports it rather than failing
        return None
    return tokens(json.dumps([t.model_dump(exclude_none=True) for t in tools]))


def detect_tools(home: Path) -> list[dict]:
    found = []
    for name, commands, folders in tool_locations(home):
        on_path = any(which(c) for c in commands)
        config = any(f.exists() for f in folders)
        if on_path or config:
            found.append({"tool": name, "command": on_path, "config": config})
    return found


HOOK_EVENTS = ("precompact", "guard", "coord", "gate")   # what may follow `titrate hook claude-code`; nothing means the router


def _hook_event(kind: str) -> list[str]:
    return kind.split(":")[1:]   # "hook" is the router, "hook:precompact" the compaction hook


def _command_runs(text: str, kind: str) -> bool:
    """A shell command string such as `titrate hook claude-code precompact` that runs this kind of hook."""
    words = [w.strip("\"',[]{}") for w in text.split()]   # also inside a JSON value
    for i in range(len(words) - 2):
        if Path(words[i]).stem.lower().startswith("titrate") and words[i + 1:i + 3] == ["hook", "claude-code"]:
            event = words[i + 3:i + 4]
            return (event if event and event[0] in HOOK_EVENTS else []) == _hook_event(kind)
    return False


def _mentions_titrate(data, kind: str) -> bool:
    """Walk parsed settings: an MCP server named titrate, a hook command that runs `titrate hook`, or the plugin."""
    if kind == "plugin":
        enabled = data.get("enabledPlugins") if isinstance(data, dict) else None
        return isinstance(enabled, dict) and any(k.startswith("titrate@") and v for k, v in enabled.items())
    if kind == "mcp-toml":
        servers = data.get("mcp_servers")
        return isinstance(servers, dict) and "titrate" in servers
    stack = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            command = Path(str(item.get("command", ""))).stem.lower()
            args = ["hook", "claude-code", *_hook_event(kind)]
            if kind.startswith("hook") and item.get("args") == args and command.startswith("titrate"):
                return True   # the exec form `titrate install` writes
            for key, value in item.items():
                if kind == "mcp" and key in ("mcpServers", "servers") and isinstance(value, dict) and "titrate" in value:
                    return True
                stack.append(value)
        elif isinstance(item, list):
            stack.extend(item)
        elif kind.startswith("hook") and isinstance(item, str) and _command_runs(item, kind):
            return True
    return False


def doubled(connections: dict[str, bool]) -> bool:
    """True when the Claude Code plugin and a `titrate install` hook or MCP entry are both connected."""
    return connections.get("Claude Code plugin", False) and (
        connections.get("Claude Code hook", False) or connections.get("Claude Code MCP", False))


def _text_mentions(text: str, kind: str) -> bool:
    if kind.startswith("hook"):
        event = "".join(rf',\s*"{e}"' for e in _hook_event(kind))
        exec_form = re.search(rf'"hook",\s*"claude-code"{event}\s*\]', text)
        return bool(exec_form) or any(_command_runs(line, kind) for line in text.splitlines())
    return {"mcp": '"titrate"', "plugin": '"titrate@', "mcp-toml": "[mcp_servers.titrate]"}[kind] in text


def detect_connections(home: Path) -> dict[str, bool]:
    result = {}
    for label, (kind, files) in connection_files(home).items():
        result[label] = False
        for path in files:
            try:
                if path.stat().st_size > MAX_CONFIG_BYTES:
                    continue
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            try:
                found = _mentions_titrate(tomllib.loads(text) if kind == "mcp-toml" else json.loads(text), kind)
            except ValueError:   # not plain JSON (comments, for example) or not TOML: fall back to a text search
                found = _text_mentions(text, kind)
            if found:
                result[label] = True
                break
    return result


def cache_size(folder: Path) -> int:
    total = 0
    for p in folder.glob("*") if folder.is_dir() else []:
        try:
            total += p.stat().st_size if p.is_file() else 0
        except OSError:
            continue   # a concurrent hook may replace a file between listing and reading it
    return total


def project_report(start: Path, memory_on: bool = False) -> dict | None:
    """The project titrate.toml found from start: its packs and rules, which instruction files are out of date, and
    its team notes folder, counted when memory is on."""
    from .project import ProjectError, find_project, parse_project, plan_rules

    path = find_project(start)
    if path is None:
        return None
    try:
        settings, ignored = parse_project(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, ProjectError) as exc:
        return {"file": display_path(path), "error": str(exc)}
    plan = plan_rules(path.parent, settings.get("rules", []))
    stale = [s["file"] for s in plan if s["status"] not in ("unchanged", "kept")]
    out = {"file": display_path(path), "packs": settings.get("packs"), "rules": settings.get("rules", []),
           "ignored": ignored, "out_of_date": stale}
    if settings.get("notes"):
        out["notes"] = team_report(path.parent, settings["notes"]) if memory_on else {"folder": settings["notes"]}
    return out


def team_report(root: Path, rel: str) -> dict:
    """The team notes folder with its note count, as a refresh would index it, or the reason it is not read."""
    out: dict = {"folder": rel}
    try:
        from .memory import team
        from .memory.settings import load
        from .memory.store import SkippedName, iter_team, team_exclude
        from .project import notes_folder

        shared = team.Team("", root, rel, notes_folder(root, rel))   # only the folder is walked here
        errors: list[OSError] = []
        out["notes"] = sum(1 for _ in iter_team(shared, errors, team_exclude(load(), shared)))
        out["left_out"] = sum(isinstance(e, SkippedName) for e in errors)
    except Exception as exc:   # doctor only reports
        out["problem"] = str(exc) or type(exc).__name__
    return out


def memory_report() -> dict:
    """Off, or on with its note count, folder, index health and recall's ledger. Read only; a problem is reported,
    never raised."""
    try:
        from .memory.api import overview
        from .memory.settings import load

        cfg = load()
        out = overview(cfg)
    except Exception as exc:
        return {"enabled": None, "error": str(exc) or type(exc).__name__}
    if out.get("recall"):
        try:
            from .memory.review import ledger, snapshot

            out["ledger"] = ledger(cfg, snapshot(cfg, cache_dir()))
        except Exception:   # the ledger is a nicety; the Memory line stands without it
            pass
    return out


def gate_report() -> dict | None:
    """The machine's memory and the heavy commands running, when the gate is on; a problem is reported, never raised."""
    from . import gate

    if not gate.enabled():
        return None
    try:
        return gate.report()
    except Exception as exc:
        return {"problem": str(exc) or type(exc).__name__}


def coord_report(start: Path) -> dict:
    """The sessions at work in this project; a problem is reported, never raised."""
    from . import coord

    try:
        now = coord.status(start) if (coord.state_dir() / "state.json").exists() else {"sessions": [], "paused": False}
    except (coord.CoordError, OSError) as exc:
        return {"problem": str(exc)}
    return {"sessions": len(now["sessions"]), "claims": sum(len(s["claims"]) for s in now["sessions"]), "paused": now["paused"]}


def report(home: Path | None = None, budget: int | None = None, start: Path | None = None) -> dict:
    import titrate

    home = home or Path.home()
    root = content_root()
    skills = discover(root)
    memory = memory_report()
    from .ladder import config as ladder_config
    from .ladder import ledger

    ladder, ladder_problem = ladder_config()
    from .coord import enabled as coord_enabled

    coord = coord_report(start or Path.cwd()) if coord_enabled() else None
    on = {"memory": bool(memory.get("enabled")), "ladder": ladder is not None, "coord": coord is not None}
    mcp = mcp_tokens(**on)
    if mcp is not None and memory.get("enabled"):
        memory["mcp_tokens"] = mcp - (mcp_tokens(**{**on, "memory": False}) or 0)
    if mcp is not None and coord is not None:
        coord["mcp_tokens"] = mcp - (mcp_tokens(**{**on, "coord": False}) or 0)
    cache = cache_dir()
    costs = {
        "list every skill up front": listing_tokens(skills),
    }
    forms = terse_forms(root, skills)
    if forms:
        # The listing a plugin or skills folder would carry, with terse forms where they tested as accurate.
        costs["list every skill, terse"] = listing_tokens(skills, forms)
    costs |= {
        "router hook (standing)": 0,
        "router hook (per hint)": HOOK_POINTER_TOKENS,
        "compaction hook (each)": compact_tokens(),
    }
    from .agents import discover as discover_agents
    from .agents import listing_tokens as agent_tokens
    from .config import load_manifest

    agents = discover_agents(root)
    if agents:
        costs["agents, all (standing)"] = agent_tokens(agents)
    installed: dict[str, int] = {}
    installed_tokens: dict[str, int] = {}
    by_name = {a.name: a for a in discover_agents()}   # your own agents cost the same as the library's
    for change in load_manifest()["changes"]:
        file, tool = change.get("file"), change.get("tool")
        if change.get("kind") == "agent" and isinstance(file, str) and file and isinstance(tool, str) and Path(file).is_file():
            installed[tool] = installed.get(tool, 0) + 1
            agent = by_name.get(Path(file).stem)
            installed_tokens[tool] = installed_tokens.get(tool, 0) + (agent_tokens([agent]) if agent else 0)
    if memory.get("recall"):
        from .hooks import MEMORY_NOTICE, memory_line

        costs["memory recall (per note)"] = tokens(memory_line(*MEMORY_SAMPLE))
        costs["memory recall (notice)"] = tokens(MEMORY_NOTICE)
    if mcp is not None:
        costs["MCP tools (standing)"] = mcp
    data = {
        "version": titrate.__version__,
        "skills": len(skills),
        "skills_folder": display_path(root),
        "token_costs": costs,
        "tools_found": detect_tools(home),
        "connections": detect_connections(home),
        "cache_folder": display_path(cache),
        "cache_bytes": cache_size(cache),
        "mcp_extra_installed": mcp is not None,
        "memory": memory,
        "agents": {"available": len(agents), "installed": installed},
    }
    if coord is not None:
        data["coord"] = coord
    gate = gate_report()
    if gate is not None:
        data["gate"] = gate
    if ladder is not None:
        data["ladder"] = {"model": ladder["model"], "host": ladder["host"], **ledger()}
    if ladder_problem:
        data.setdefault("settings_problems", []).append(ladder_problem)
    project = project_report(start or Path.cwd(), memory_on=bool(memory.get("enabled")))
    if project:
        data["project"] = project
    from .config import trusted_projects
    from .project import skipped_projects

    skipped = skipped_projects(start or Path.cwd())
    if skipped:
        data["project_files_not_used"] = [{"file": display_path(p), "reason": why} for p, why in skipped]
    from .agents import mine_problems

    mine = mine_problems()
    if mine:
        data["own_files_not_used"] = [{"file": display_path(p), "reason": why} for p, why in mine]
    if trusted_projects()[1]:
        data["settings_problems"] = data.get("settings_problems", []) + trusted_projects()[1]
    from .guard import rules_for

    rules, problems = rules_for(start or Path.cwd())
    if rules or problems:
        data["guard"] = {"rules": [name for name, _, _ in rules], "problems": problems}
    if budget is not None:
        standing = (mcp or 0) + max(installed_tokens.values(), default=0)   # the busiest tool's agent list
        data["budget"] = {"tokens": budget, "standing_cost": standing, "over": standing > budget,
                          "mcp_measured": mcp is not None}
    return data


def render_memory(m: dict) -> str:
    line = _memory_state(m)
    line += f"; its MCP tools add ~{m['mcp_tokens']:,} tokens" if m.get("mcp_tokens") else ""
    line += f"\n  Warning: {m['exposed']}" if m.get("exposed") else ""
    if m.get("ledger", {}).get("pointers"):
        from .memory.review import ledger_line

        line += f"\n  {ledger_line(m['ledger'])} (details: titrate memory review)"
    return line


def render_coord(c: dict, hooked: bool) -> str:
    if "problem" in c:
        state = c["problem"]
    else:
        s, n = c["sessions"], c["claims"]
        state = f"{s} session{'s' * (s != 1)} in this project holding {n} claim{'s' * (n != 1)}"
    return (f"Coord: {'paused here' if c.get('paused') else 'on'}, {state}" + (f"; its MCP tools add ~{c['mcp_tokens']:,} tokens" if c.get("mcp_tokens") else "")
            + ("" if hooked else "; Claude Code hooks not connected, run titrate install --coord"))


def _memory_state(m: dict) -> str:
    if "error" in m:
        return f"Memory: settings not readable ({m['error']})"
    if not m["enabled"]:
        return "Memory: off (turn it on with: titrate memory on)"
    where = display_path(m["data_dir"])
    if m["index"] == "ok":
        return f"Memory: on, {m['notes']:,} note{'s' * (m['notes'] != 1)} in {where}, index ok, {_recall(m)}"
    if m["index"] == "missing":
        return f"Memory: on, in {where}, index not built yet (titrate memory rebuild), {_recall(m)}"
    return (f"Memory: on, in {where}, index {m['index']}; it is rebuilt from the notes when memory next opens,"
            f" {_recall(m)}")


def _recall(m: dict) -> str:
    return "recall on" if m.get("recall") else "recall off (titrate memory recall on)"


def _team_line(n: dict) -> str:
    if "problem" in n:
        return f"{n['folder']}, not read: {n['problem']}"
    if "notes" not in n:
        return f"{n['folder']}, not read while memory is off"
    left = f", {n['left_out']} left out (see memory_status)" if n.get("left_out") else ""
    return f"{n['folder']}, {n['notes']:,} team note{'s' * (n['notes'] != 1)}{left}"


def render(data: dict) -> str:
    lines = [f"Titrate {data['version']}: {data['skills']} skills in {data['skills_folder']}", "", "Token cost"]
    for label, value in data["token_costs"].items():
        lines.append(f"  {label:<28} ~{value:,} tokens")
    if not data["mcp_extra_installed"]:
        lines.append('  MCP tools                    not available (install the extra: titrate-ai[mcp])')
    lines += ["", "AI tools found"]
    if data["tools_found"]:
        for t in data["tools_found"]:
            how = " and ".join(x for x, ok in (("command", t["command"]), ("settings", t["config"])) if ok)
            lines.append(f"  {t['tool']:<15} ({how})")
    else:
        lines.append("  none")
    lines += ["", "Titrate connected"]
    connected = [k for k, v in data["connections"].items() if v]
    lines += [f"  {k}" for k in connected] or ["  nowhere yet"]
    if doubled(data["connections"]):
        lines.append("  The plugin and `titrate install` both connect Claude Code, so hints and MCP tools come twice;"
                     " keep one (`titrate uninstall --keep-data` leaves only the plugin).")
    if "project" in data:
        p = data["project"]
        lines += ["", f"Project: {p['file']}"]
        if "error" in p:
            lines.append(f"  not used: {p['error']}")
        else:
            lines.append(f"  packs  {', '.join(p['packs']) if p['packs'] else 'not set, so your own choice applies'}")
            lines.append(f"  rules  {', '.join(p['rules']) or 'none'}")
            if p["ignored"]:
                lines.append(f"  ignored  {', '.join(p['ignored'])}")
            if "notes" in p:
                lines.append(f"  notes  {_team_line(p['notes'])}")
            stale = p["out_of_date"]
            lines.append(f"  out of date: {', '.join(stale)}; run titrate sync" if stale else "  instruction files in sync")
    if data.get("project_files_not_used"):
        lines += ["", *(f"Not using {s['file']}: {s['reason']}" for s in data["project_files_not_used"])]
    if data.get("own_files_not_used"):
        lines += ["", *(f"Not using your {s['file']}: {s['reason']}" for s in data["own_files_not_used"])]
    if data.get("settings_problems"):
        lines += ["", *(f"Settings: ignoring {p}" for p in data["settings_problems"])]
    hooked = data["connections"].get("Claude Code guard hook")
    if "guard" in data or hooked:
        g = data.get("guard", {"rules": [], "problems": []})
        count = f"{len(g['rules'])} rule{'s' * (len(g['rules']) != 1)}"
        lines += ["", f"Guard: {count} ({', '.join(g['rules']) or 'add some in the [guard] table of your settings'})"
                  + ("" if hooked else "; not connected, run titrate install --guard"),
                  *(f"  ignoring {p}" for p in g["problems"])]
    lines += ["", render_memory(data["memory"])]
    hooked = data["connections"].get("Claude Code coord hooks")
    if "coord" in data:
        lines.append(render_coord(data["coord"], bool(hooked)))
    elif hooked:
        lines.append("Coord: off, though its Claude Code hooks are connected (turn it on with: titrate coord on)")
    hooked = data["connections"].get("Claude Code gate hooks")
    if "gate" in data:
        from .gate import describe

        g = data["gate"]
        lines.append("Gate: on, " + (f"but lets everything through: {g['problem']}" if "problem" in g else describe(g))
                     + ("" if hooked else "; not connected, run titrate install --gate"))
    elif hooked:
        lines.append("Gate: off, though its Claude Code hooks are connected (turn it on with: titrate gate on)")
    if "ladder" in data:
        lad = data["ladder"]
        n, saved = lad.get("chores", 0), -(-lad.get("file_chars", 0) // CHARS_PER_TOKEN)
        done = (f"{n} chore{'s' * (n != 1)} since {lad.get('since', 'the start')}, about {saved} tokens of files it "
                "read so your main model did not" if n else "no chores yet")
        lines += [f"Model ladder: {lad['model']} at {lad['host']}; {done}"]
    installed = data["agents"]["installed"]
    if installed:
        lines += ["Agents: " + ", ".join(f"{n} in {tool}" for tool, n in installed.items())]
    lines += [f"Router cache: {data['cache_bytes'] // 1024} KB in {data['cache_folder']}"]
    if "budget" in data:
        b = data["budget"]
        verdict = "over your budget" if b["over"] else "within your budget"
        lines.append(f"Budget: standing cost ~{b['standing_cost']:,} of {b['tokens']:,} tokens, {verdict}")
        if not b["mcp_measured"]:
            lines.append("  (MCP tools not available, so their cost was not counted)")
    return printable("\n".join(lines))   # a cloned repository chose some of these names
