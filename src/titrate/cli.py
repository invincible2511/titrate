"""The `titrate` command."""

from __future__ import annotations

import argparse
import json
import os
import sys

from second_brain.look import paint, person

import titrate

from .skills import CURATED, discover, roles

HTTP_PORT = 8766  # `titrate mcp --http`


def cmd_list(args: argparse.Namespace) -> int:
    from .skills import MINE

    skills = discover()
    groups = [r["id"] for r in roles()] + [CURATED, MINE]
    if args.role:
        if args.role not in groups:
            print(f"titrate: unknown role {args.role!r}; choose from: {', '.join(groups)}", file=sys.stderr)
            return 2
        skills = [s for s in skills if s.group == args.role]
    if args.json:
        rows = [{"name": s.name, "group": s.group, "summary": s.summary} for s in skills]
        print(json.dumps(rows, indent=2))
        return 0
    width = max((len(s.name) for s in skills), default=0)
    for group in groups:
        members = [s for s in skills if s.group == group]
        if not members:
            continue
        print(f"{group} ({len(members)})")
        for s in members:
            print(f"  {s.name:<{width}}  {s.summary}")
        print()
    print(f"{len(skills)} skills")
    return 0


def _hits(hits) -> None:
    """The skills found, as a person reads them: lines that fit the window, and no score."""
    import shutil
    import textwrap

    from .router import display_path

    columns = min(100, max(40, shutil.get_terminal_size().columns - 1))
    for h in hits:
        print()
        print(paint(h.name, "bold", "brand"))
        print(textwrap.fill(h.summary, columns, initial_indent="  ", subsequent_indent="  "))
        print(paint(f"  {display_path(h.path)}", "soft"))


def cmd_route(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .project import effective_packs
    from .router import candidates, display_path, load_index, suggest

    index = load_index(packs=effective_packs(Path.cwd()))
    prompt = " ".join(args.prompt)
    hits, sure = (candidates(index, prompt), True) if args.candidates else suggest(index, prompt)
    if args.json:
        print(json.dumps([{"name": h.name, "score": h.score, "summary": h.summary, "path": h.path,
                           **({} if sure else {"possible": True})} for h in hits],
                         indent=2))
        return 0
    if not hits:
        print("No skill needed for this request.")
        return 0
    if not sure:
        print("No skill stands out. Possible ones, if one fits:")
    if person():
        _hits(hits)
        return 0
    for h in hits:
        print(f"{h.name}  ({h.score})\n  {h.summary}\n  {display_path(h.path)}")
    return 0


def cmd_chore(args: argparse.Namespace) -> int:
    from .ladder import LadderError, chore

    try:
        result = chore(args.task, files=args.file or [])
    except LadderError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2
    print(result["answer"])
    print(f"({result['model']}: {result['prompt_tokens']} tokens in, {result['completion_tokens']} out)", file=sys.stderr)
    return 0


def cmd_new(args: argparse.Namespace) -> int:
    from .new import NewError, create
    from .router import display_path

    try:
        files = create(args.kind, args.name, args.description)
    except NewError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2
    for path in files:
        print(f"Created {display_path(path)}")
    if args.kind == "skill":
        print("Fill in its steps, add a few requests that should pick it to triggers.yml, then try it:")
        print(f'  titrate find "a request that needs {args.name}"')
    else:
        print("Fill in its steps and tools, then add it to Claude Code and OpenCode:")
        print(f"  titrate install --no-hook --no-mcp --agents {args.name}")
    return 0


def cmd_hook(args: argparse.Namespace) -> int:
    from .hooks import run

    return run(args.event)


def parse_address(text: str) -> tuple[str, int]:
    """`--http [HOST:]PORT`, or HOST alone for the default port. Loopback only, since the server has no
    authentication; localhost becomes 127.0.0.1, so a name lookup can never point it at another address."""
    import ipaddress

    wrong = ValueError(f"--http takes [HOST:]PORT, HOST or PORT, with a port from 1 to 65535, not {text!r}")
    if text.startswith("["):
        host, _, rest = text[1:].partition("]")
        if rest and not rest.startswith(":"):
            raise wrong
        port = rest[1:]
    elif text.count(":") == 1:
        host, _, port = text.partition(":")
    elif text.isascii() and text.isdigit():
        host, port = "", text
    else:
        host, port = text, ""  # a name, an IPv4 address or a bare IPv6 address
    host = host or "127.0.0.1"
    if host.lower() == "localhost":
        host = "127.0.0.1"
    port = port or str(HTTP_PORT)
    if not (port.isascii() and port.isdigit() and 0 < int(port) < 65536):
        raise wrong
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise ValueError(f"refusing to listen on {host}: the HTTP server has no authentication, so it only listens "
                         "on this machine (127.0.0.1, ::1 or localhost)")
    return host, int(port)


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import main as serve

    try:
        address = None if args.http is None else parse_address(args.http)
    except ValueError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2
    return serve(address)


def cmd_doctor(args: argparse.Namespace) -> int:
    from .doctor import render, report

    data = report(budget=args.budget)
    print(json.dumps(data, indent=2) if args.json else render(data))
    return 1 if data.get("budget", {}).get("over") else 0


def cmd_ui(args: argparse.Namespace) -> int:
    from pathlib import Path

    from second_brain.ui import server, window

    from .ui.api import PAGE, Api

    def show(address: str) -> None:
        if args.no_open or not window.show(address, app=not args.browser):
            print(f"Open this address within two minutes. It works once: {address}", flush=True)

    api = Api(Path.cwd())
    address = server.running(PAGE, api.state) if args.port is None else None
    if address:
        print("The dashboard is open already.")
        show(address)
        return 0
    try:
        started = server.start(PAGE, api, args.port)
    except OSError as exc:
        print(f"titrate: port {args.port} cannot be used: {exc.strerror or exc}", file=sys.stderr)
        return 2
    print("The dashboard is running. Close it with Ctrl+C; it also stops half an hour after its page is closed.", flush=True)
    server.serve(started, lambda: show(started.address()))
    return 0


def _port(text: str) -> int:
    if not (text.isascii() and text.isdigit() and 0 < int(text) < 65536):
        raise argparse.ArgumentTypeError("must be a number from 1 to 65535")
    return int(text)


def _ask_yes(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _parse_packs(text: str) -> tuple[list[str] | str, str]:
    """(pack ids, or "all"; error message) for a --packs value."""
    packs = [p.strip() for p in text.split(",") if p.strip()]
    if packs == ["all"]:
        return "all", ""
    known = [r["id"] for r in roles()] + [CURATED]
    unknown = [p for p in packs if p not in known]
    if unknown:
        return packs, f"unknown pack {', '.join(unknown)}; choose from: {', '.join(known)}"
    return packs, ""


def _parse_agents(text: str) -> tuple[list, str]:
    """(the library agents named in a comma-separated list, or all of them for "all"; a problem, if any)."""
    from .agents import discover

    every = discover()
    if not every:
        return [], "no agents found in the library that came with this titrate"
    if text == "all":
        return every, ""
    wanted = [n.strip() for n in text.split(",") if n.strip()]
    unknown = sorted(set(wanted) - {a.name for a in every})
    if unknown or not wanted:
        return [], f"unknown agents: {', '.join(unknown) or 'none named'}; see `titrate install --agents` or the agents/ folder of ai-skills-library"
    return [a for a in every if a.name in wanted], ""


def cmd_install(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .config import SettingsError, settings_path
    from .install import ALL_SKILLS, find_executable, install, plan, report_lines

    home = Path.home()
    exe = args.exe
    if args.recommended:
        from .install import RECOMMENDED, second_brain_connections

        for feature in RECOMMENDED:
            setattr(args, feature, True)
        args.memory = args.memory or not second_brain_connections(home)   # its notes and tools would come twice
    features = tuple(f for f in ("compact", "guard", "coord", "gate") if getattr(args, f))
    agents, error = _parse_agents(args.agents) if args.agents is not None else ([], "")
    if error:
        print(f"titrate: {error}", file=sys.stderr)
        return 2
    connect = args.hook or args.mcp or features or agents or args.memory   # with none, install only saves the pack choice
    if not exe and (args.hook or args.mcp or features):   # agents are plain files and need no lasting command
        exe, reason = find_executable()
        if not exe:
            print(f"titrate: {reason}", file=sys.stderr)
            return 2
    packs, error = _parse_packs(args.packs) if args.packs else (None, "")
    if error:
        print(f"titrate: {error}", file=sys.stderr)
        return 2
    if packs == "all":
        packs = ALL_SKILLS
    steps = plan(home, hook=args.hook, mcp=args.mcp, features=features, agents=agents, memory=args.memory)
    print("Titrate will:" if steps or not connect else "No supported AI tools found to connect.")
    for step in steps:
        print(f"  - {step}")
    print(f"  - save your choices in {settings_path()}")
    if args.dry_run:
        return 0
    if steps and not args.yes and not (sys.stdin.isatty() and _ask_yes("Go ahead?")):
        print("Nothing changed.")
        return 1
    try:
        changes = install(home, exe, hook=args.hook, mcp=args.mcp, packs=packs, features=features, agents=agents,
                          memory=args.memory)
    except SettingsError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2
    for line in report_lines(changes):
        print(line)
    if args.memory:
        _say_if_twice()
    if args.hook:
        from .router import prepare

        prepare(exe)
    return 0


def _say_if_twice() -> None:
    from pathlib import Path

    from .install import TWICE, second_brain_connections

    places = second_brain_connections(Path.home())
    if places:
        print(TWICE.format(", ".join(places)))


def cmd_sync(args: argparse.Namespace) -> int:
    import os
    from pathlib import Path

    from . import project

    found = project.find_project(Path.cwd())
    skipped = project.skipped_projects(Path.cwd())
    for path, why in skipped:
        print(f"titrate: not using {path}: {why}", file=sys.stderr)
    here = Path.cwd() / project.PROJECT_FILE
    if os.path.lexists(here) and not (found and project._same_file(found, here)):
        # writing here would replace a file someone keeps, with every key the edit does not set lost
        if not any(project._same_file(p, here) for p, _ in skipped):
            print(f"titrate: not using {here}: it is your own settings file, not a project file", file=sys.stderr)
        print(f"titrate: nothing changed; sync never reads or writes a {project.PROJECT_FILE} it does not use",
              file=sys.stderr)
        return 2
    root = found.parent if found else Path.cwd()
    changes: dict[str, list[str] | None] = {}
    if args.packs:
        packs, error = _parse_packs(args.packs)
        if error:
            print(f"titrate: {error}", file=sys.stderr)
            return 2
        changes["packs"] = None if packs == "all" else packs
    if args.rules:
        rules = [r.strip() for r in args.rules.split(",") if r.strip()]
        unknown = [r for r in rules if r not in project.RULES]
        if rules != ["none"] and unknown:
            print(f"titrate: unknown rule {', '.join(unknown)}; choose from: {', '.join(project.RULES)} or none",
                  file=sys.stderr)
            return 2
        changes["rules"] = None if rules == ["none"] else rules
    if not found and not changes:
        print("titrate: no titrate.toml here or in any folder above. Create one in this folder with, for example:\n"
              "  titrate sync --packs software-developer,qa-tester --rules agents,cursor", file=sys.stderr)
        return 1
    path = root / project.PROJECT_FILE
    try:
        old = path.read_bytes().decode("utf-8") if found else None
        text = old
        if changes and (found or any(changes.values())):
            project.check_project_path(root, path)
            text = project.edit_project(old, changes)
        settings, dropped = project.parse_project(text) if text is not None else ({}, [])
    except (OSError, UnicodeDecodeError, project.ProjectError) as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2
    if settings.get("notes"):
        try:
            project.notes_folder(root, settings["notes"])
        except project.ProjectError as exc:
            dropped.append(str(exc))
    if dropped:
        print(f"titrate: ignoring unknown entries in {project.PROJECT_FILE}: {', '.join(dropped)}", file=sys.stderr)
    plan = project.plan_rules(root, settings.get("rules", []))
    if changes and text is not None:
        status = "added" if old is None else "unchanged" if text == old else "updated"
        plan.insert(0, {"file": project.PROJECT_FILE, "path": path, "status": status, "text": text})
    for step in plan:
        print(f"{step['file']}: {step['status']}" + (f", {step['reason']}" if step.get("reason") else ""))
    if not plan:
        print("Nothing to sync.")
    if args.dry_run:
        return 0
    if any(s["status"] == "skipped" for s in plan):
        print("titrate: nothing changed; fix the files marked skipped, then try again", file=sys.stderr)
        return 2
    if args.check:
        stale = [s for s in plan if s["status"] not in ("unchanged", "kept")]
        if stale:
            print("Out of date; run: titrate sync")
        return 1 if stale else 0
    # titrate.toml goes last: if a write fails, the instruction files differ from it and `--check` says so.
    try:
        project.apply_rules(root, sorted(plan, key=lambda s: s["file"] == project.PROJECT_FILE))
    except project.ProjectError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    from second_brain.connect import memory_folders

    from .install import uninstall
    from .router import display_path

    delete, notes = args.delete_data, args.delete_notes
    if notes and not delete:
        print("titrate: --delete-notes goes with --delete-data", file=sys.stderr)
        return 2
    if not args.keep_data and not delete:
        from .wizard import choose_uninstall, interactive

        if not interactive():
            print("titrate: say --keep-data or --delete-data", file=sys.stderr)
            return 2
        deletable = [(count, folder) for folder, count, inside in memory_folders() if inside and count]
        try:
            choice = choose_uninstall(notes=(sum(c for c, _ in deletable), display_path(deletable[0][1]))
                                      if deletable else None)
        except KeyboardInterrupt:
            choice = None
        if choice is None:
            print("Nothing changed.")
            return 1
        delete, notes = choice != "keep", choice == "delete-notes"
    elif delete and not args.yes:
        what = "your settings and data, and your memory notes" if notes else "your settings and data"
        if not (sys.stdin.isatty() and _ask_yes(f"Delete {what}? This cannot be undone.")):
            print("Nothing changed.")
            return 1
    for line in uninstall(delete_data=delete, delete_notes=notes):
        print(line)
    from second_brain.program import way

    from .install import program

    remove = way(program())["remove"]
    if remove:
        print(f"Your AI tools no longer use Titrate. To remove the program too, close them and run: {remove}")
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    from second_brain.program import update

    from .install import program

    return update(program(), lambda: args.yes or sys.stdin.isatty() and _ask_yes("Go ahead?"))


def cmd_home(parser: argparse.ArgumentParser) -> int:
    from . import home

    def do(*words: str):
        args = parser.parse_args(words)
        return args.func(args)

    return home.run({"dashboard": lambda: do("dashboard"), "find": lambda words: do("find", "--", words),
                     "setup": lambda: do("setup"), "doctor": lambda: do("doctor"), "update": lambda: do("update")})


def cmd_setup(args: argparse.Namespace) -> int:
    from .wizard import interactive, run

    if not interactive():
        print("titrate: setup asks questions, so it needs a terminal; use `titrate install --yes` in scripts",
              file=sys.stderr)
        return 2
    from .config import SettingsError

    try:
        return run()
    except SettingsError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print()
        print("Nothing changed.")
        return 1


def cmd_memory(args: argparse.Namespace) -> int:
    from second_brain.commands import run

    args.command = args.memory_command
    code = run(args)
    if args.command == "on" and code == 0:
        _say_if_twice()
    return code


def _clock(at: float) -> str:
    import time

    return time.strftime("%H:%M", time.localtime(at))


def _notice(shown) -> None:
    """Said before any words another session chose: the AI in a session reads this output too."""
    from .coord import NOTICE

    if any(shown):
        print(NOTICE)


def _held(conflicts: list[dict]) -> None:
    _notice(c["reason"] for c in conflicts)
    for c in conflicts:
        why = f": {c['reason']}" if c["reason"] else ""
        print(f"{c['path']} is held by {c['held_by']} until {_clock(c['until'])}{why}")


def cmd_coord(args: argparse.Namespace) -> int:
    from . import coord

    try:
        return _coord(args, coord)
    except coord.CoordError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2


def _turn(table: str, on: bool) -> bool:
    """Set enabled in one of the settings' tables, keeping everything else in the file; False, and why, if it cannot."""
    from .config import SettingsError, change

    try:
        change(table, "enabled", on)
    except SettingsError as exc:
        print(f"titrate: {table} was not turned {'on' if on else 'off'}: {exc}", file=sys.stderr)
        return False
    return True


def cmd_gate(args: argparse.Namespace) -> int:
    from . import gate

    if args.action != "status":
        on = args.action == "on"
        if not _turn("gate", on):
            return 2
        print("Gate is on; the Claude Code hook it needs is added by: titrate install --gate" if on
              else "Gate is off: every command starts at once. titrate run still waits for room.")
        return 0
    try:
        print(f"Gate: {'on' if gate.enabled() else 'off'}, {gate.describe(gate.report())}")
    except Exception as exc:
        print(f"titrate: this machine's memory could not be read ({exc}), so the gate lets everything through",
              file=sys.stderr)
        return 1
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from .gate import run

    argv = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
    if not argv:
        print("titrate: name a command to run, such as: titrate run -- npm test", file=sys.stderr)
        return 2
    return run(argv, None if args.wait is None else max(0.0, args.wait) * 60)


def _indented(text: str) -> str:
    """So that no line of a message can pass for one that Titrate printed."""
    return text.replace("\n", "\n    ")


def _removed(sent: dict) -> None:
    if sent["removed"]:
        print(f"Taken out before sending: {', '.join(sent['removed'])}", file=sys.stderr)


def _labels(coord, here) -> dict[str, str]:
    """What to call each session here, those that have left included. For people only: titles come from chats, and an AI
    session can run these commands too."""
    from .titles import distinct

    key = coord._key(here)
    return distinct({**coord.labels(coord.log(key, 5000)), **coord.overview(key)["labels"]})


def _which(coord, here, typed: str) -> str:
    """The short name of the session a person means, by that name or by its title."""
    labels = _labels(coord, here)
    if typed in labels:
        return typed
    title = typed.strip().casefold()
    found = [name for name, label in labels.items() if label.casefold() in (title, f"{title} ({name})".casefold())]
    if len(found) > 1:
        raise coord.CoordError(f'"{typed}" is the title of {" and ".join(sorted(found))}; give one of those names')
    return found[0] if found else typed


def _coord_log(entries: list[dict], labels: dict[str, str]) -> None:
    import time

    done = {"join": "joined", "leave": "left", "claim": "claimed", "release": "released", "note": "wrote to",
            "handoff": "handed over to", "pause": "paused coord", "resume": "resumed coord", "stop": "stopped",
            "purge": "purged a session", "clash": "wanted", "free": "released"}
    _notice(e["text"] for e in entries)

    def called(names) -> str:   # a clash can name several
        return " and ".join(f'"{labels[n]}"' if n in labels else n for n in str(names or "").split(" and "))

    for e in entries:
        what = e.get("paths") or called(e.get("to") or e.get("name"))
        line = f"{called(e['who'])} {done.get(e['action'], e['action'])} {', '.join(map(str, what)) if isinstance(what, list) else what}"
        line += f" and {e['more']} more" if e.get("more") else ""
        line += {"clash": f", held by {called(e.get('name'))}", "free": f" from {called(e.get('name'))}"}.get(e["action"], "")
        if e.get("text"):
            line += f": {_indented(e['text'])}"
        print(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(e['at']))} {line.rstrip()}")
    if not entries:
        print("Nothing has happened in this project yet")


def _coord(args: argparse.Namespace, coord) -> int:
    from pathlib import Path

    here, action = Path.cwd(), args.coord_command
    if action in ("on", "off"):
        on = action == "on"
        if not _turn("coord", on):
            return 2
        if on:
            print("Coord is on: titrate mcp offers the coord tools the next time your AI tools start.")
            print("To have Claude Code claim the files it edits and warn about clashes: titrate install --coord")
        else:
            print("Coord is off: its hooks stay quiet and its MCP tools refuse, and go the next time your AI tools start.")
        return 0
    paths = [str(here / p) for p in getattr(args, "paths", [])]   # as typed in this folder, not the project root
    if action == "pause":
        coord.pause(here)
        print("Coord is paused in this project. Carry on with: titrate coord resume")
        return 0
    if action == "resume":
        print("Coord goes on in this project" if coord.resume(here) else "Coord was not paused in this project")
        return 0
    if action == "stop":
        name = _which(coord, here, args.name)
        coord.stop(here, name)
        print(f"{args.name} is out of coord and its claims are released. Let it back in with: titrate coord resume")
        return 0
    if action == "purge":
        name = _which(coord, here, args.name)
        if args.yes and name != args.name:   # nobody is asked, and a title can be anything a chat was about
            print(f'titrate: "{args.name}" is the title of {name}; with --yes, give that name', file=sys.stderr)
            return 2
        if not args.yes:
            if not sys.stdin.isatty():
                print("titrate: purge cannot be undone; add --yes to confirm", file=sys.stderr)
                return 2
            if any(s["name"] == name for s in coord.status(here)["sessions"]):
                print(f"{args.name} is at work here now. It is put out of coord, and its next message starts a new hint history.")
            if not _ask_yes(f"Erase what Titrate kept about {args.name}? This cannot be undone."):
                print("Nothing changed.")
                return 1
        if coord.purge(here, name):
            print(f"{args.name} is out of coord, and its messages, log lines and hint history are erased. "
                  "Your notes were not touched.")
        else:
            print(f"{args.name} is out of coord, and its messages and log lines are erased. No hint history is on record "
                  "under this name. Your notes were not touched.")
        return 0
    if action == "log":
        _coord_log(coord.log(here, args.limit), _labels(coord, here) if person() else {})
        return 0
    if action == "status":
        if args.json:
            from . import gate

            key = coord._key(here)
            now = coord.overview(key)
            del now["projects"]   # other projects are not this folder's business
            try:
                held = gate.held_back() if gate.enabled() else []
            except Exception:   # this system cannot say
                held = []
            print(json.dumps({"project": key, **now, "held": held}))
            return 0
        now = coord.status(here)
        sessions, labels = now["sessions"], _labels(coord, here) if person() else {}
        if now["paused"]:
            print("Paused by you; carry on with: titrate coord resume")
        _notice(c["reason"] for s in sessions for c in s["claims"])
        if not sessions:
            print("No sessions have joined in this project")
        for s in sessions:
            if s["name"] in labels:
                print(paint(labels[s["name"]], "bold"))
            print(f"{'  ' if labels else ''}{s['name']} (joined {_clock(s['started'])}, last seen {_clock(s['seen'])})")
            for c in s["claims"]:
                print(f"  {c['path']} until {_clock(c['until'])}" + (f": {c['reason']}" if c["reason"] else ""))
        return 0
    if action == "join":
        joined = coord.join(here, args.name)
        print(f"Joined as {joined['name']}")
        print(f"Key: {joined['key']}")
        print("Pass it as --key, or set TITRATE_COORD_KEY to it. It is shown only once.")
        return 0
    key = args.key or os.environ.get("TITRATE_COORD_KEY")
    if action == "check":
        conflicts = coord.check(here, paths, key)
        _held(conflicts)
        if not conflicts:
            print("Free")
        return 1 if conflicts else 0
    if not key:
        raise coord.CoordError("no session key; run titrate coord join, then pass --key or set TITRATE_COORD_KEY")
    if action == "claim":
        result = coord.claim(key, paths, args.minutes, args.reason)
        for path in result["claimed"]:
            print(f"Claimed {path}")
        _held(result["conflicts"])
        return 1 if result["conflicts"] else 0
    if action == "release":
        released = coord.release(key, paths or None)
        print("\n".join(f"Released {path}" for path in released) or "Nothing to release")
    elif action == "send":
        _removed(coord.send(key, args.to, args.text))
        print(f"Sent to {args.to}")
    elif action == "inbox":
        messages = coord.inbox(key, unread_only=not args.all)
        _notice(m["text"] for m in messages)
        for m in messages:
            kind = " (handoff)" if m["kind"] == "handoff" else ""
            print(f"{_clock(m['at'])} {m['from']} to {m['to']}{kind}: {_indented(m['text'])}")
        if not messages:
            print("No messages" if args.all else "No new messages")
    elif action == "handoff":
        _removed(coord.handoff(key, args.note))
        print("Left your note for every session and released your claims")
    else:
        coord.leave(key)
        print("Left; your claims are released")
    return 0


class _ReadArgumentError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    # `titrate memory read` answers in JSON, bad arguments included, for the programs that call it
    json_errors = False

    def error(self, message: str) -> None:
        if self.json_errors:
            raise _ReadArgumentError(message)
        super().error(message)


def _days(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError("must be a whole number of days, 1 or more")
    return n


def _add_coord(sub) -> None:
    coord = sub.add_parser("coord", help="let AI sessions in one project see each other, claim files and leave notes")
    actions = coord.add_subparsers(dest="coord_command", metavar="action", required=True)
    actions.add_parser("on", help="offer the coord tools over MCP and let the Claude Code hooks take part")
    actions.add_parser("off", help="stop both; the commands below always work")
    status = actions.add_parser("status", help="who is here and what they hold")
    status.add_argument("--json", action="store_true", help="print JSON")
    log = actions.add_parser("log", help="what the sessions here did, and the messages of the last seven days")
    log.add_argument("--limit", type=int, default=20, metavar="N", help="the newest N entries (default: 20)")
    actions.add_parser("pause", help="stop all sharing in this project until you resume it")
    actions.add_parser("resume", help="end the pause, and let stopped sessions back in")
    stop = actions.add_parser("stop", help="put one session out of coord and release its claims; its other work goes on")
    stop.add_argument("name", help="its title, or its name from status")
    purge = actions.add_parser("purge", help="put one session out and erase its messages, log lines and hint history; "
                                             "your notes stay")
    purge.add_argument("name", help="its title, or its name from status or log")
    purge.add_argument("--yes", action="store_true", help="do not ask")
    join = actions.add_parser("join", help="join this project and get a session key")
    join.add_argument("--name", help="a short name for this session (default: cli-1, cli-2 and so on)")

    def keyed(name: str, text: str) -> argparse.ArgumentParser:
        action = actions.add_parser(name, help=text)
        action.add_argument("--key", help="your session key (default: the TITRATE_COORD_KEY environment variable)")
        return action

    claim = keyed("claim", "say you are working on files or folders; exits 1 when another session holds one")
    claim.add_argument("paths", nargs="+", metavar="path")
    claim.add_argument("--minutes", type=int, default=30, help="how long to hold them, up to 480 (default: 30)")
    claim.add_argument("--reason", default="", help="what you are doing, shown to the others")
    check = keyed("check", "see whether another session holds these; exits 1 when one does")
    check.add_argument("paths", nargs="+", metavar="path")
    release = keyed("release", "let go of your claims")
    release.add_argument("paths", nargs="*", metavar="path", help="only these (default: all of yours)")
    send = keyed("send", "leave a message for another session")
    send.add_argument("to", help="a session name from status, or all")
    send.add_argument("text")
    inbox = keyed("inbox", "read your new messages")
    inbox.add_argument("--all", action="store_true", help="also those you have read")
    handoff = keyed("handoff", "leave a note for whoever continues, and release your claims")
    handoff.add_argument("note")
    keyed("leave", "leave the project and release your claims")
    coord.set_defaults(func=cmd_coord)


def _add_gate(sub) -> None:
    gate = sub.add_parser("gate", help="hold heavy commands back while this machine is short of memory or busy")
    gate.add_argument("action", nargs="?", choices=["status", "on", "off"], default="status",
                      help="status (the default), or turn the Claude Code hook on or off")
    gate.set_defaults(func=cmd_gate)
    run = sub.add_parser("run", help="run a heavy command once this machine has room for it, at low priority")
    run.add_argument("--wait", type=float, metavar="MINUTES",
                     help="how long to wait for room (default: 10, or 1 inside Claude Code)")
    run.add_argument("argv", nargs=argparse.REMAINDER, metavar="command", help="the command and its arguments, after --")
    run.set_defaults(func=cmd_run)


def _add_memory(sub) -> None:
    memory = sub.add_parser("memory", help="your own notes, kept on this computer and found again by your AI tools")
    actions = memory.add_subparsers(dest="memory_command", metavar="action", required=True, parser_class=_Parser,
                                    help="add, forget, on, off, recall, where, check, rebuild, backup, drill, read, review or"
                                         " import")
    add = actions.add_parser("add", help="save a note, from the words you give or from piped text")
    add.add_argument("text", nargs="*", help="the note; leave it out to read piped text")
    add.add_argument("--file", metavar="PATH", help="save the text of this file")
    add.add_argument("--title", help="its title (default: a heading, or the first line)")
    add.add_argument("--type", help="its type, such as decision or runbook")
    add.add_argument("--tags", metavar="A,B", help="its tags, separated by commas")
    place = add.add_mutually_exclusive_group()
    place.add_argument("--global", dest="globally", action="store_true",
                       help="for every project (default: this folder's project, if it is one)")
    place.add_argument("--team", action="store_true", help="into the project's shared notes folder")
    add.add_argument("--anyway", action="store_true", help="save it even when a note already says the same")
    forget = actions.add_parser("forget", help="move a note to the trash folder, or put one back")
    forget.add_argument("note", nargs="*", help="its title, file name or id")
    which = forget.add_mutually_exclusive_group()
    which.add_argument("--undo", action="store_true", help="put back the latest forgotten note, or the one you name")
    which.add_argument("--list", action="store_true", help="show the forgotten notes")
    actions.add_parser("on", help="turn memory on")
    actions.add_parser("off", help="turn memory off; your notes stay where they are")
    recall = actions.add_parser("recall", help="turn note pointers in the Claude Code hook on or off (on by default)")
    recall.add_argument("state", choices=["on", "off"], help="on or off")
    where = actions.add_parser("where", help="the namespace a folder's notes belong to")
    where.add_argument("dir", nargs="?", default=".", help="the folder (default: this one)")
    actions.add_parser("check", help="integrity check, note counts and free space")
    actions.add_parser("rebuild", help="recreate the index from the notes (no server may be running)")
    actions.add_parser("backup", help="copy every note and a snapshot of the index to backup_dir")
    actions.add_parser("drill", help="restore check: the latest snapshot opens and every note has a backup copy")
    review = actions.add_parser("review", help="read-only report: notes that may need a better title, a"
                                " replacement or a merge, and what recall costs and gives")
    review.add_argument("--json", action="store_true", help="the report as JSON, for AI tools and scripts")
    review.add_argument("--days", type=_days, metavar="N", help="list notes not opened for N days (default: fade_days,"
                        " or 180 when fading is off)")
    imp = actions.add_parser("import", help="copy the notes of another memory folder, or of a backup, into memory")
    imp.add_argument("path", help="the other memory folder, the one holding notes/ and index.db, or a backup_dir")
    read = actions.add_parser("read", help="read-only JSON view of the notes (works beside a running server)")
    read.json_errors = True
    ops = read.add_subparsers(dest="op", required=True, parser_class=_Parser, help="meta, list, search or get")
    ops.add_parser("meta", help="counts per namespace and type")
    listing = ops.add_parser("list", help="newest notes first, with paging")
    search = ops.add_parser("search", help="keyword search with snippets")
    search.add_argument("--q", required=True, metavar="TEXT", help="the words to look for")
    get = ops.add_parser("get", help="one note by id, its text capped at one million characters")
    get.add_argument("--id", required=True, metavar="ID", help="the id from list or search")
    for op in (listing, search, get):
        op.add_argument("--ns", action="append", default=[], metavar="NS", help="namespace (repeatable; default all)")
    for op in (listing, search):
        op.add_argument("--type", metavar="T", help='only notes of this type ("" for notes with none)')
        op.add_argument("--limit", type=int, default=50 if op is listing else 10, metavar="N",
                        help="at most this many, up to " + ("200 (default 50)" if op is listing else "50 (default 10)"))
        op.add_argument("--superseded", action="store_true", help="include notes superseded by a newer one")
    listing.add_argument("--offset", type=int, default=0, metavar="N", help="skip this many, for the next page")
    for op in ops.choices.values():
        op.json_errors = True
    memory.set_defaults(func=cmd_memory)


class _Version(argparse.Action):
    """Looks the version up only when asked: that takes longer than all the rest of the hook, which starts here too."""

    def __call__(self, parser, *_) -> None:
        print(f"titrate {titrate.__version__}")
        parser.exit()


GROUPS = (("Every day", ("dashboard", "find", "list", "memory", "new", "update")),
          ("Set up", ("setup", "install", "doctor", "sync", "uninstall")),
          ("Several sessions and heavy work", ("coord", "gate", "run", "chore")),
          ("Used by your AI tools", ("mcp", "hook")))


class _Main(argparse.ArgumentParser):
    """The first page of help, with the commands in groups instead of one long list."""

    def format_help(self) -> str:
        import shutil
        import textwrap

        about = {name: a.help or "" for x in self._actions if isinstance(x, argparse._SubParsersAction)
                 for a in x._choices_actions for name in [a.dest.split(" ")[0]]}
        columns = min(100, max(50, shutil.get_terminal_size().columns - 1))
        lines = [paint("Titrate", "bold", "brand") + ": skills, memory, teamwork and protection for your AI tools.", "",
                 "  titrate            your home screen, or the guided setup the first time",
                 "  titrate <command>  one of these; add --help to see its options"]
        for title, names in GROUPS:
            lines += ["", paint(title, "bold")]
            for name in names:
                first, *rest = textwrap.wrap(about.get(name, ""), columns - 14) or [""]
                lines += [f"  {name:<11} {first}", *(" " * 14 + line for line in rest)]
        return "\n".join([*lines, "", "  --version   show the version", ""])


def build_parser() -> argparse.ArgumentParser:
    parser = _Main(prog="titrate")
    parser.add_argument("--version", action=_Version, nargs=0, help="show program's version number and exit")
    sub = parser.add_subparsers(dest="command", metavar="command", parser_class=argparse.ArgumentParser)
    listing = sub.add_parser("list", help="list the skills that ship with Titrate")
    listing.add_argument("--role", help="only skills for this role (or 'curated')")
    listing.add_argument("--json", action="store_true", help="print JSON")
    listing.set_defaults(func=cmd_list)
    routing = sub.add_parser("find", aliases=["route"], help="find the skill that fits a task")
    routing.add_argument("prompt", nargs="+", help="the request, as you would type it to your AI tool")
    routing.add_argument("--candidates", action="store_true",
                         help="show the best few skills by score instead of only confident suggestions")
    routing.add_argument("--json", action="store_true", help="print JSON")
    routing.set_defaults(func=cmd_route)
    chore = sub.add_parser("chore", help="hand a simple task about files to your cheaper model (the [ladder] in your settings)")
    chore.add_argument("task", help="what to do, such as: list the failing tests and why")
    chore.add_argument("--file", action="append", metavar="PATH", help="a text file it reads; repeat for more")
    chore.set_defaults(func=cmd_chore)
    new = sub.add_parser("new", help="start your own skill or agent from a template")
    new.add_argument("kind", choices=["skill", "agent"], help="skill or agent")
    new.add_argument("name", help="lowercase words joined by hyphens, such as writing-release-notes")
    new.add_argument("description", help="what it does and when to use it, in the words people would type")
    new.set_defaults(func=cmd_new)
    hook = sub.add_parser("hook", help="run as an AI tool hook (reads the event from stdin)")
    hook.add_argument("tool", choices=["claude-code"])
    hook.add_argument("event", nargs="?", help="the Claude Code event: precompact, guard, coord or gate (default: a prompt)")
    hook.set_defaults(func=cmd_hook)
    serve = sub.add_parser("mcp", help="run as an MCP server over stdio: find_skill, get_skill, memory and coord when they are on, and chore with a model ladder")
    serve.add_argument("--http", nargs="?", const="", metavar="[HOST:]PORT",
                       help=f"serve over HTTP at /mcp instead, one server for every AI tool on this machine "
                            f"(default 127.0.0.1:{HTTP_PORT}; loopback addresses only)")
    serve.set_defaults(func=cmd_mcp)
    doctor = sub.add_parser("doctor", help="show token costs, AI tools found and where Titrate is connected")
    doctor.add_argument("--budget", type=int, help="your own standing token budget; warns and exits 1 when over")
    doctor.add_argument("--json", action="store_true", help="print JSON")
    doctor.set_defaults(func=cmd_doctor)
    ui = sub.add_parser("dashboard", aliases=["ui"], help="open the dashboard: AI sessions at work, their log, your skills and Titrate's settings")
    ui.add_argument("--browser", action="store_true", help="open it in a browser tab instead of a window of its own")
    ui.add_argument("--no-open", action="store_true", help="only print the address")
    ui.add_argument("--port", type=_port, metavar="PORT", help="use this port (default: 8767, or a free one)")
    ui.set_defaults(func=cmd_ui)
    setup = sub.add_parser("setup", help="guided setup: choose skills and connect your AI tools")
    setup.set_defaults(func=cmd_setup)
    inst = sub.add_parser("install", help="connect Titrate to the AI tools found on this machine")
    inst.add_argument("--recommended", action="store_true", help="the usual choice: skills, memory, session sharing and "
                      "overload protection")
    inst.add_argument("--no-hook", dest="hook", action="store_false", help="skip the Claude Code router hook")
    inst.add_argument("--no-mcp", dest="mcp", action="store_false", help="skip MCP server entries")
    inst.add_argument("--compact", action="store_true", help="Claude Code: keep decisions and the next step when a "
                      "session is compacted")
    inst.add_argument("--agents", nargs="?", const="all", metavar="NAMES",
                      help="Claude Code and OpenCode: add the library's agents, or only these comma-separated ones")
    inst.add_argument("--guard", action="store_true", help="Claude Code: stop shell commands that match your [guard] rules")
    inst.add_argument("--coord", action="store_true", help="turn coord on, and in Claude Code warn when two sessions "
                      "work on the same files")
    inst.add_argument("--gate", action="store_true", help="Claude Code: hold heavy commands back while this machine is "
                      "short of memory or busy")
    inst.add_argument("--memory", action="store_true", help="turn memory on: your own notes, found again by your AI tools")
    inst.add_argument("--packs", help="comma-separated packs to route to, or 'all' (default: keep the saved choice)")
    inst.add_argument("--exe", help="path of the titrate command for hooks and MCP (default: found on PATH)")
    inst.add_argument("--dry-run", action="store_true", help="show what would change and stop")
    inst.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    inst.set_defaults(func=cmd_install)
    update = sub.add_parser("update", help="update Titrate, however it was installed")
    update.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    update.set_defaults(func=cmd_update)
    sync = sub.add_parser("sync", help="apply this project's shared titrate.toml: packs and instruction files")
    sync.add_argument("--packs", help="comma-separated packs this project routes to, or 'all' to drop the project's choice so each "
                      "person's own applies")
    sync.add_argument("--rules", help="instruction files to keep in sync (agents, cursor, gemini, copilot), or 'none'")
    sync.add_argument("--check", action="store_true", help="change nothing; exit 1 if anything is out of date (for CI)")
    sync.add_argument("--dry-run", action="store_true", help="show what would change and stop")
    sync.set_defaults(func=cmd_sync)
    uninst = sub.add_parser("uninstall", help="remove Titrate from your AI tools; keep or delete your data")
    keep = uninst.add_mutually_exclusive_group()
    keep.add_argument("--keep-data", action="store_true", help="remove Titrate only, keep your settings")
    keep.add_argument("--delete-data", action="store_true",
                      help="also delete your Titrate settings and data, not your notes")
    uninst.add_argument("--delete-notes", action="store_true",
                        help="with --delete-data, also delete your memory notes in Titrate's own folder")
    uninst.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    uninst.set_defaults(func=cmd_uninstall)
    _add_coord(sub)
    _add_gate(sub)
    _add_memory(sub)
    return parser


def _parse(parser: argparse.ArgumentParser, argv: list[str]) -> argparse.Namespace | int:
    if [w for w in argv if not w.startswith("-")][:2] != ["memory", "read"]:
        return parser.parse_args(argv)
    try:
        return parser.parse_args(argv)
    except (argparse.ArgumentError, _ReadArgumentError) as exc:
        message = f"bad arguments: {exc}"
    except SystemExit as exc:
        if exc.code == 0:   # --help
            raise
        message = "bad arguments: unrecognized arguments"
    print(json.dumps({"ok": False, "error": message}))
    return 1


def main(argv: list[str] | None = None) -> int:
    from .quick import use_utf8

    use_utf8()
    # On Windows titrate.exe is also an archive on this list. Python would open it to look for packages and keep it open,
    # and then no update could replace it as long as an AI tool runs `titrate mcp`.
    if sys.path and sys.path[0].lower().endswith(".exe"):
        del sys.path[0]
    parser = build_parser()
    args = _parse(parser, list(sys.argv[1:] if argv is None else argv))
    if isinstance(args, int):
        return args
    try:
        if hasattr(args, "func"):
            return args.func(args)
        from .wizard import interactive

        if interactive():   # a bare `titrate` in a terminal: the guided setup once, then the home screen
            from .home import is_set_up

            return cmd_home(parser) if is_set_up() else cmd_setup(args)
        parser.print_help()
        return 0
    except FileNotFoundError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
