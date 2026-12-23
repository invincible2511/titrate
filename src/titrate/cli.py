"""The `titrate` command."""

from __future__ import annotations

import argparse
import json
import sys

import titrate

from .skills import CURATED, discover, roles


def cmd_list(args: argparse.Namespace) -> int:
    skills = discover()
    groups = [r["id"] for r in roles()] + [CURATED]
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


def cmd_route(args: argparse.Namespace) -> int:
    from .router import candidates, display_path, load_index, route

    index = load_index()
    prompt = " ".join(args.prompt)
    hits = candidates(index, prompt) if args.candidates else route(index, prompt)
    if args.json:
        print(json.dumps([{"name": h.name, "score": h.score, "summary": h.summary, "path": h.path} for h in hits],
                         indent=2))
        return 0
    if not hits:
        print("No skill needed for this request.")
        return 0
    for h in hits:
        print(f"{h.name}  ({h.score})\n  {h.summary}\n  {display_path(h.path)}")
    return 0


def cmd_hook(args: argparse.Namespace) -> int:
    from .hooks import claude_code

    try:
        out = claude_code(sys.stdin.read())
        if out:
            print(out)
    except Exception:
        pass  # a hook must never block the user's request
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import main as serve

    try:
        serve()
    except ModuleNotFoundError as exc:
        if not (exc.name == "mcp" or (exc.name or "").startswith("mcp.")):
            raise
        print('titrate: the MCP server needs an extra package. Install it with: pip install "titrate-ai[mcp]"',
              file=sys.stderr)
        return 2
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from .doctor import render, report

    data = report(budget=args.budget)
    print(json.dumps(data, indent=2) if args.json else render(data))
    return 1 if data.get("budget", {}).get("over") else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="titrate", description="Exactly enough context for your AI tools.")
    parser.add_argument("--version", action="version", version=f"titrate {titrate.__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")
    listing = sub.add_parser("list", help="list the skills that ship with Titrate")
    listing.add_argument("--role", help="only skills for this role (or 'curated')")
    listing.add_argument("--json", action="store_true", help="print JSON")
    listing.set_defaults(func=cmd_list)
    routing = sub.add_parser("route", help="show which skills a request would load, if any")
    routing.add_argument("prompt", nargs="+", help="the request, as you would type it to your AI tool")
    routing.add_argument("--candidates", action="store_true",
                         help="show the best few skills by score instead of only confident suggestions")
    routing.add_argument("--json", action="store_true", help="print JSON")
    routing.set_defaults(func=cmd_route)
    hook = sub.add_parser("hook", help="run as an AI tool hook (reads the event from stdin)")
    hook.add_argument("tool", choices=["claude-code"])
    hook.set_defaults(func=cmd_hook)
    serve = sub.add_parser("mcp", help="run as an MCP server over stdio (find_skill and get_skill)")
    serve.set_defaults(func=cmd_mcp)
    doctor = sub.add_parser("doctor", help="show token costs, AI tools found and where Titrate is connected")
    doctor.add_argument("--budget", type=int, help="your own standing token budget; warns and exits 1 when over")
    doctor.add_argument("--json", action="store_true", help="print JSON")
    doctor.set_defaults(func=cmd_doctor)
    return parser


def _use_utf8() -> None:
    # Windows consoles default to a legacy code page; AI tools send and expect UTF-8.
    for stream, errors in ((sys.stdin, "strict"), (sys.stdout, "replace"), (sys.stderr, "replace")):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors=errors)


def main(argv: list[str] | None = None) -> int:
    _use_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        print(f"titrate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
