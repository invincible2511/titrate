"""Connect Titrate to AI tools, and take it out again.

Rules every change follows:
- Only tools that are already installed are touched; no settings are created for tools the user does not have.
- A settings file is backed up, parsed, given or relieved of Titrate's entry only, and written back. Everything
  else in it is kept. A file that is not plain JSON, or not shaped as expected, is never rewritten: the user gets
  the exact snippet to paste instead.
- An existing `titrate` entry that Titrate did not write is left alone.
- Every change is recorded as soon as it is made, so uninstall removes exactly what install added, keeps any edits
  made since, and keeps a record of anything it could not remove so a later uninstall can try again.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import time
import tomllib
from pathlib import Path

from second_brain.connect import claude_state

from . import config
from .doctor import app_config_dir
from .router import display_path, is_titrate, which, write_atomic

HOOK_ARGS = ["hook", "claude-code"]
HOOK_TIMEOUT = 10   # seconds; the router answers in well under one
PROMPT = "UserPromptSubmit"
COORD_ARGS = [*HOOK_ARGS, "coord"]
GATE_ARGS = [*HOOK_ARGS, "gate"]
# Claude Code hooks Titrate can add: the event, with ":coord" or ":gate" after it for one more hook on it, then the
# matcher, if any, and the arguments after `titrate`. On one event each hook has its own arguments, so one handler is
# never mistaken for another, and the router's stay as earlier releases wrote them.
CLAUDE_HOOKS = {
    PROMPT: (None, HOOK_ARGS),
    "PreCompact": (None, [*HOOK_ARGS, "precompact"]),
    "PreToolUse": ("Bash|PowerShell", [*HOOK_ARGS, "guard"]),
    "SessionStart:coord": (None, COORD_ARGS),
    "UserPromptSubmit:coord": (None, COORD_ARGS),
    "PreToolUse:coord": ("Edit|MultiEdit|Write|NotebookEdit|mcp__.*coord_join", COORD_ARGS),
    "SessionEnd:coord": (None, COORD_ARGS),
    "PreToolUse:gate": ("Bash|PowerShell", GATE_ARGS),
    "PostToolUse:gate": ("Bash|PowerShell", GATE_ARGS),
    "PostToolUseFailure:gate": ("Bash|PowerShell", GATE_ARGS),
}
HOOK_FIELDS = {   # where a hook differs from the usual timeout, or need not be waited for
    "PreToolUse:gate": {"timeout": 60, "statusMessage": "Checking that this machine has room"},
    "PostToolUse:gate": {"async": True},
    "PostToolUseFailure:gate": {"async": True},
}
# Optional Claude Code features: the settings key, the hooks it needs, and what install says it adds.
FEATURES = {
    "hints": ((PROMPT,), "name the skill that fits a request"),
    "compact": (("PreCompact",), "keep decisions, open questions and the next step when a session is compacted"),
    "guard": (("PreToolUse",), "stop shell commands that match your guard rules"),
    "coord": (tuple(h for h in CLAUDE_HOOKS if h.endswith(":coord")),
              "let sessions in one project see each other, claim the files they edit and leave messages"),
    "gate": (tuple(h for h in CLAUDE_HOOKS if h.endswith(":gate")),
             "hold heavy commands back while this machine is short of memory or busy with others"),
}
INSTALL_COMMAND = "uv tool install titrate-ai"
KEPT = "kept, because it changed after Titrate added it"
DONE = {"removed", "nothing to remove", "file is gone", KEPT}
OWN_INDEX = re.compile(r"(index|usage)\.db(-wal|-shm)?|(writer|backup)\.lock|\.snapshot-.*\.db")
WORKS = ("added", "updated", "already there")
RECOMMENDED = ("coord", "gate")   # with the hook, the MCP tools and memory: what a new install gets unless told otherwise
RECOMMENDED_TOKENS = 1500   # about what that adds to each AI session; a test measures it, so that setup need not
ALL_SKILLS = "all"   # packs value that clears an earlier choice of packs


def claude_dir(home: Path) -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")


def codex_dir(home: Path) -> Path:
    return Path(os.environ.get("CODEX_HOME") or home / ".codex")


def mcp_targets(home: Path, exe: str) -> list[dict]:
    """Tools configured through a JSON file: where the file is, where servers live in it, and Titrate's entry."""
    app = app_config_dir(home)
    plain = {"command": exe, "args": ["mcp"]}
    opencode = home / ".config" / "opencode"
    return [
        {"tool": "Claude Desktop", "folder": app / "Claude", "file": app / "Claude" / "claude_desktop_config.json",
         "keys": ["mcpServers"], "entry": plain},
        {"tool": "Cursor", "folder": home / ".cursor", "file": home / ".cursor" / "mcp.json",
         "keys": ["mcpServers"], "entry": plain},
        {"tool": "Windsurf", "folder": home / ".codeium" / "windsurf",
         "file": home / ".codeium" / "windsurf" / "mcp_config.json", "keys": ["mcpServers"], "entry": plain},
        {"tool": "Gemini CLI", "folder": home / ".gemini", "file": home / ".gemini" / "settings.json",
         "keys": ["mcpServers"], "entry": plain},
        {"tool": "VS Code (Copilot)", "folder": home / ".copilot", "file": home / ".copilot" / "mcp-config.json",
         "keys": ["mcpServers"], "entry": {"type": "stdio", "command": exe, "args": ["mcp"], "tools": ["*"]}},
        {"tool": "OpenCode", "folder": opencode, "file": opencode / "opencode.json", "keys": ["mcp", "servers"],
         "entry": {"type": "local", "command": [exe, "mcp"]}, "unless": opencode / "opencode.jsonc"},
    ]


def find_executable() -> tuple[str | None, str]:
    """An absolute path to a lasting `titrate` command, or None with the reason."""
    found = _on_path()
    lasting = lasting_command(found) or _uv_command()
    if lasting:
        # absolute(), not resolve(): a package manager's symlink keeps working after upgrades, its target may not.
        return str(Path(lasting).absolute()), ""
    if found:
        return None, f"titrate is running from a temporary uvx environment; install it for good with: {INSTALL_COMMAND}"
    return None, f"the titrate command is not on PATH; install it with: {INSTALL_COMMAND}"


def _on_path() -> list[str]:
    """Every titrate command on PATH, not the first alone: uvx and npx put their own short-lived copy in front of an installed one."""
    return [exe for folder in os.environ.get("PATH", "").split(os.pathsep) for exe in [which("titrate", path=folder)] if exe]


def lasting_command(found: list[str] | None = None) -> str | None:
    return next((exe for exe in (_on_path() if found is None else found) if not _temporary(exe)), None)


def program():
    """This program, for the code it shares with the second brain that updates or removes one, however it was installed."""
    from second_brain.program import Program

    import titrate

    return Program("Titrate", "titrate-ai", "titrate", titrate.__version__, __file__, lambda: lasting_command() or "",
                   ("npm", "scoop", "homebrew"), "git pull --recurse-submodules")


def _temporary(exe: str) -> bool:
    path = exe.replace(os.sep, "/").lower()
    return any(part in path for part in ("/archive-v0/", "/uv/cache/", "/.cache/uv/", "/_npx/"))


def _uv_command() -> str | None:
    """The command `uv tool install` made, also while its folder is not on PATH yet, as right after installing uv."""
    uv = which("uv")
    if not uv:
        return None
    try:
        folder = subprocess.run([uv, "tool", "dir", "--bin"], capture_output=True, encoding="utf-8", errors="replace",
                                timeout=30).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    return which("titrate", path=folder) if folder else None


def _read_json(path: Path) -> tuple[dict | None, str]:
    """(data, problem). Missing file gives an empty dict; anything not a plain JSON object is a problem, not data."""
    if not path.exists():
        return {}, ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None, "is not plain JSON (it may have comments), so Titrate will not rewrite it"
    return (data, "") if isinstance(data, dict) else (None, "does not hold a JSON object")


def _backup(path: Path, tool: str) -> str | None:
    if not path.exists():
        return None
    folder = config.backups_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)   # copies of tool settings may hold tokens
    slug = re.sub(r"[^a-z0-9]+", "-", tool.lower()).strip("-")
    stem = f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}-{path.name}"
    target, n = folder / stem, 1
    while target.exists():
        n += 1
        target = folder / f"{n}-{stem}"
    shutil.copy2(path, target)
    return str(target)


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps(data, indent=2) + "\n")


def _is_our_hook(handler, event: str = PROMPT) -> bool:
    return isinstance(handler, dict) and handler.get("args") == CLAUDE_HOOKS[event][1] and is_titrate(handler.get("command", ""))


def _event(hook: str) -> str:
    return hook.partition(":")[0]


def _event_groups(data: dict, event: str) -> list | None:
    """The event's list of handler groups, created if absent; None when the file is shaped in a way Titrate will not touch."""
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        return None
    groups = hooks.setdefault(event, [])
    if not isinstance(groups, list) or not all(isinstance(g, dict) and isinstance(g.get("hooks", []), list) for g in groups):
        return None
    return groups


def add_claude_hook(home: Path, exe: str, event: str = PROMPT) -> dict:
    path = claude_dir(home) / "settings.json"
    record = {"tool": "Claude Code", "kind": "hook", "file": str(path), **({} if event == PROMPT else {"event": event})}
    data, problem = _read_json(path)
    groups = _event_groups(data, _event(event)) if data is not None else None
    if groups is None:
        return {**record, "status": "skipped", "reason": problem or "has hooks in an unexpected shape"}
    ours = [h for g in groups for h in g.get("hooks", []) if _is_our_hook(h, event)]
    if ours and all(h["command"] == exe for h in ours):
        return {**record, "status": "already there"}
    backup = _backup(path, "Claude Code")
    for handler in ours:   # the command moved, after a reinstall for example
        handler["command"] = exe
    if not ours:
        matcher, args = CLAUDE_HOOKS[event]
        handler = {"type": "command", "command": exe, "args": args, "timeout": HOOK_TIMEOUT, **HOOK_FIELDS.get(event, {})}
        groups.append({**({"matcher": matcher} if matcher else {}), "hooks": [handler]})
    _write_json(path, data)
    return {**record, "status": "added", "backup": backup}


def _moved_hooks(home: Path, exe: str) -> list[str]:
    """The Claude Code hooks Titrate added earlier for a command that is somewhere else now."""
    hooks = (_read_json(claude_dir(home) / "settings.json")[0] or {}).get("hooks")
    if not isinstance(hooks, dict):
        return []
    return [event for event in CLAUDE_HOOKS for g in _event_groups({"hooks": hooks}, _event(event)) or []
            for h in g.get("hooks", []) if _is_our_hook(h, event) and h["command"] != exe]


def remove_claude_hook(path: Path, event: str = PROMPT) -> str:
    if not path.exists():
        return "file is gone"
    data, problem = _read_json(path)
    if data is None:
        return problem
    hooks, name = data.get("hooks"), _event(event)
    groups = hooks.get(name) if isinstance(hooks, dict) else None
    if not isinstance(groups, list):
        return "nothing to remove"
    kept, changed = [], False
    for group in groups:
        handlers = group.get("hooks") if isinstance(group, dict) else None
        if isinstance(handlers, list):
            mine = [h for h in handlers if _is_our_hook(h, event)]
            if mine:
                changed = True
                rest = [h for h in handlers if not _is_our_hook(h, event)]
                if not rest:
                    continue
                group = {**group, "hooks": rest}
        kept.append(group)
    if not changed:
        return "nothing to remove"
    if kept:
        hooks[name] = kept
    else:
        del hooks[name]
        if not hooks:
            del data["hooks"]
    _write_json(path, data)
    return "removed"


def _container(data: dict, keys: list[str], create: bool) -> dict | None:
    node = data
    for key in keys:
        if key not in node and create:
            node[key] = {}
        node = node.get(key)
        if not isinstance(node, dict):
            return None
    return node


def _is_our_entry(entry) -> bool:
    """An MCP entry Titrate wrote, possibly for an older path of the titrate command."""
    if not isinstance(entry, dict):
        return False
    command = entry.get("command")
    parts = command if isinstance(command, list) else [command, *(entry.get("args") or [])]
    return bool(parts) and is_titrate(parts[0]) and list(parts[1:]) == ["mcp"]


def add_json_mcp(target: dict) -> dict:
    record = {"tool": target["tool"], "kind": "mcp", "file": str(target["file"]), "keys": target["keys"],
              "entry": target["entry"]}
    snippet_body: dict = {"titrate": target["entry"]}
    for key in reversed(target["keys"]):
        snippet_body = {key: snippet_body}
    snippet = json.dumps(snippet_body)
    if target.get("unless") and target["unless"].exists():
        return {**record, "status": "skipped", "paste": snippet,
                "reason": f"uses {target['unless'].name}, which may hold comments, so Titrate will not edit it"}
    data, problem = _read_json(target["file"])
    node = _container(data, target["keys"], create=True) if data is not None else None
    if node is None:
        return {**record, "status": "skipped", "paste": snippet, "reason": problem or "has servers in an unexpected shape"}
    if node.get("titrate") == target["entry"]:
        return {**record, "status": "already there"}
    if "titrate" in node and not _is_our_entry(node["titrate"]):
        return {**record, "status": "skipped", "reason": "already has a different entry named titrate; left as it is"}
    backup = _backup(target["file"], target["tool"])
    node["titrate"] = target["entry"]
    _write_json(target["file"], data)
    return {**record, "status": "added", "backup": backup}


def remove_json_mcp(path: Path, keys: list[str], entry: dict | None = None) -> str:
    if not path.exists():
        return "file is gone"
    data, problem = _read_json(path)
    if data is None:
        return problem
    node = _container(data, keys, create=False)
    if node is None or "titrate" not in node:
        return "nothing to remove"
    if entry is not None and node["titrate"] != entry and not _is_our_entry(node["titrate"]):
        return "nothing to remove"   # someone changed it since; it is theirs now
    del node["titrate"]
    parents = [(data, keys[0])]
    for i in range(1, len(keys)):
        parents.append((_container(data, keys[:i], create=False), keys[i]))
    for parent, key in reversed(parents):   # drop containers that only held Titrate's entry
        if parent[key]:
            break
        del parent[key]
    _write_json(path, data)
    return "removed"


def _run_mcp_cli(record: dict, action: str, cmd: list[str], env: dict | None = None) -> dict:
    try:
        # the claude and codex commands may be batch files that start node, which Windows looks for in the current folder too
        result = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                                env={**(env or os.environ), "NoDefaultCurrentDirectoryInExePath": "1"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {**record, "status": "skipped", "reason": str(exc)}
    if result.returncode == 0:
        return {**record, "status": "added" if action == "add" else "removed"}
    message = (result.stderr or result.stdout).strip()
    if action == "remove" and "not found" in message.lower():
        return {**record, "status": "nothing to remove"}   # already removed by hand
    return {**record, "status": "skipped", "reason": message[:200]}


def claude_mcp(action: str, exe: str = "") -> dict:
    """Claude Code keeps MCP servers in its own state file, so its CLI does the edit."""
    record = {"tool": "Claude Code", "kind": "mcp-cli"}
    claude = which("claude")
    if not claude:
        if action == "remove":   # without the claude command, its entry is unused; nothing left for Titrate to do
            return {**record, "status": "nothing to remove"}
        return {**record, "status": "skipped", "reason": "the claude command is not on PATH"}
    if action == "remove":
        return _run_mcp_cli(record, action, [claude, "mcp", "remove", "titrate", "--scope", "user"])

    def add(command: str) -> dict:
        return _run_mcp_cli(record, "add", [claude, "mcp", "add", "--transport", "stdio", "--scope", "user", "titrate", "--",
                                            command, "mcp"])

    state = claude_state(Path.home())
    entry = (_container(_read_json(state)[0] or {}, ["mcpServers"], create=False) or {}).get("titrate")
    if not _is_our_entry(entry):
        return add(exe)
    if entry["command"] == exe:
        return {**record, "status": "already there"}
    # The command moved, and the CLI refuses to replace an entry.
    if any(value for key, value in entry.items() if key not in ("type", "command", "args")):
        return {**record, "status": "skipped",
                "reason": f"its entry has settings of your own; change its command to {exe} yourself, in {state}"}
    gone = claude_mcp("remove")
    if gone["status"] not in DONE:
        return gone
    added = add(exe)
    if added["status"] != "added":
        add(entry["command"])   # the old entry is better than none
    return added


def _codex_servers(path: Path) -> dict | None:
    """The mcp_servers table of Codex's config.toml, empty when there is none; None when it cannot be read."""
    if not path.exists():
        return {}
    try:
        servers = tomllib.loads(path.read_text(encoding="utf-8")).get("mcp_servers", {})
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return servers if isinstance(servers, dict) else None


def codex_mcp(action: str, path: Path, exe: str = "") -> dict:
    """Codex's CLI edits its config.toml, so Titrate never rewrites that file itself; path is that config.toml."""
    record = {"tool": "Codex", "kind": "mcp-cli", "file": str(path)}
    codex = which("codex")
    if not codex:
        if action == "remove" and not _is_our_entry((_codex_servers(path) or {}).get("titrate")):
            return {**record, "status": "nothing to remove"}
        # Kept on record, so a later uninstall from a shell where codex is on PATH can still remove the entry.
        return {**record, "status": "skipped", "reason": "the codex command is not on PATH"}
    servers = _codex_servers(path)
    if servers is None:
        return {**record, "status": "skipped", "reason": f"{path} is not valid TOML; fix it and try again"}
    entry = servers.get("titrate")
    if action == "add":
        # Codex's CLI replaces an entry of the same name without asking, so a user's own entry is checked for first.
        if entry is not None and not _is_our_entry(entry):
            return {**record, "status": "skipped",
                    "reason": "already has a different entry named titrate; left as it is"}
        if entry is not None and entry.get("command") == exe:
            return {**record, "status": "already there"}
        cmd = [codex, "mcp", "add", "titrate", "--", exe, "mcp"]
    else:
        if not _is_our_entry(entry):   # gone, or someone changed it since; it is theirs now
            return {**record, "status": "nothing to remove"}
        cmd = [codex, "mcp", "remove", "titrate"]
    # CODEX_HOME pins the CLI to the config.toml checked above, which is also the one uninstall finds recorded.
    return _run_mcp_cli(record, action, cmd, env={**os.environ, "CODEX_HOME": str(path.parent)})


def _uses_claude_mcp(home: Path) -> bool:
    return claude_dir(home).exists() and bool(which("claude"))


def agent_targets(home: Path) -> list[tuple[str, Path]]:
    """Installed tools that support subagents, each with the folder its agent files go in."""
    opencode = home / ".config" / "opencode"
    return [(tool, folder / "agents") for tool, folder in (("Claude Code", claude_dir(home)), ("OpenCode", opencode))
            if folder.exists()]


def _recorded_digest(path: Path) -> str | None:
    return next((c.get("sha256") for c in config.load_manifest()["changes"]
                 if c.get("kind") == "agent" and c.get("file") == str(path)), None)


def add_agent(tool: str, folder: Path, agent) -> dict:
    """Write one agent file; one the user wrote, or changed since Titrate wrote it, is left alone."""
    from .agents import digest, render

    path = folder / f"{agent.name}.md"
    text = render(agent, tool)
    record = {"tool": tool, "kind": "agent", "file": str(path)}
    taken = {"tool": tool, "kind": "agent", "file": str(path), "status": "skipped",
             "reason": "you already have an agent with this name"}
    status = "added"
    if path.exists() or path.is_symlink():
        try:
            current = digest(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            current = None
        recorded = _recorded_digest(path)
        if current == digest(text):   # Titrate's own text: (re)adopt it, so a lost record cannot orphan it
            return {**record, "status": "already there" if recorded == current else "updated", "sha256": current}
        if recorded is None:
            return taken
        if current != recorded:
            return {**record, "status": "skipped", "reason": KEPT}
        status = "updated"
    elif _name_taken(tool, folder, agent.name):
        return taken
    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(path, text)
    return {**record, "status": status, "sha256": digest(text)}


def _name_taken(tool: str, folder: Path, name: str) -> bool:
    """Another file already defines an agent with this name: Claude Code goes by the name inside the file, and OpenCode
    also reads a folder called agent."""
    from .skills import split_front_matter

    if tool == "OpenCode":
        return (folder.parent / "agent" / f"{name}.md").exists()
    for other in folder.glob("*.md") if folder.is_dir() else []:
        try:
            if split_front_matter(other.read_text(encoding="utf-8"))[0].get("name") == name:
                return True
        except (OSError, UnicodeDecodeError, ValueError):
            continue
    return False


def remove_agent(path: Path, recorded: str | None) -> str:
    from .agents import digest

    if not path.exists():
        return "file is gone"
    try:
        current = digest(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return KEPT
    if current != recorded:
        return KEPT
    path.unlink()
    return "removed"


def _uses_codex_mcp(home: Path) -> bool:
    return codex_dir(home).exists() and bool(which("codex"))


def plan(home: Path, hook: bool, mcp: bool, features: tuple[str, ...] = (), agents: list | None = None,
         memory: bool = False) -> list[str]:
    """What install would do, in plain words, without changing anything."""
    steps = []
    if claude_dir(home).exists():
        steps += [f"Claude Code: {FEATURES[f][1]}" for f in [*["hints"] * hook, *features]]
        if steps:
            steps.append(f"Claude Code: add the hooks for this to {display_path(claude_dir(home) / 'settings.json')}")
    if agents:
        steps += [f"{tool}: add {len(agents)} agent{'s' * (len(agents) != 1)} to {folder}"
                  for tool, folder in agent_targets(home)]
    if mcp:
        if _uses_claude_mcp(home):
            steps.append("Claude Code: add the titrate MCP server (claude mcp add --scope user)")
        if _uses_codex_mcp(home):
            steps.append(f"Codex: add the titrate MCP server to {display_path(codex_dir(home) / 'config.toml')} (codex mcp add)")
        steps += [f"{t['tool']}: add the titrate MCP server to {display_path(t['file'])}"
                  for t in mcp_targets(home, "titrate") if t["folder"].exists()]
    if memory:
        steps.append("turn memory on: your own notes, as Markdown files on this computer")
    return steps


def _record(change: dict) -> None:
    """Save an added or updated change straight away, so a later failure can never leave it untracked."""
    if change.get("status") not in ("added", "updated"):
        return
    manifest = config.load_manifest()
    entry = {k: v for k, v in change.items() if k != "status"}
    key = (change["tool"], change["kind"], change.get("file"), change.get("event"))
    for i, c in enumerate(manifest["changes"]):
        if (c.get("tool"), c.get("kind"), c.get("file"), c.get("event")) == key:
            manifest["changes"][i] = {**c, **entry}
            break
    else:
        manifest["changes"].append(entry)
    config.save_manifest(manifest)


def install(home: Path, exe: str, hook: bool, mcp: bool, packs: list[str] | str | None,
            features: tuple[str, ...] = (), agents: list | None = None, memory: bool = False) -> list[dict]:
    """Connect the installed tools. Raises config.SettingsError, before changing anything, if titrate.toml is broken.

    packs: a list limits routing to those packs, ALL_SKILLS clears any earlier limit, None keeps what was saved.
    features: optional Claude Code features from FEATURES to add.
    agents: library agents to write into Claude Code and OpenCode.
    memory: turn memory on. False leaves it as it is.
    """
    settings = config.load_settings(strict=True)
    if packs == ALL_SKILLS:
        settings.pop("packs", None)
    elif packs is not None:
        settings["packs"] = packs
    if hook or mcp or features or agents:   # saving packs alone leaves the recorded connections as they are
        settings.update({"hook": hook, "mcp": mcp})
    for name in ("coord", "gate", "memory"):
        if name in features or name == "memory" and memory:
            table = settings.get(name, {})
            if not isinstance(table, dict):
                raise config.SettingsError(f"{name} in your settings must be a table: [{name}]")
            settings[name] = {**table, "enabled": True}
    if memory:
        from second_brain.settings import load

        try:
            load(settings)
        except Exception as exc:
            raise config.SettingsError(f"memory cannot start with your settings: {exc}") from exc
    config.render_settings(settings)   # raises SettingsError now, before any tool's settings are touched
    steps = []
    if claude_dir(home).exists():
        events = [PROMPT] * hook + [h for f in features for h in FEATURES[f][0]]
        if hook or mcp or features:   # otherwise exe is not a command to rely on
            events += _moved_hooks(home, exe)
        steps += [("Claude Code", lambda h=h: add_claude_hook(home, exe, h)) for h in dict.fromkeys(events)]
    steps += [(tool, lambda t=tool, d=folder, a=agent: add_agent(t, d, a))
              for tool, folder in agent_targets(home) for agent in agents or []]
    steps += mcp_steps(home, exe) if mcp else []
    changes = _apply(steps)
    config.save_settings(settings)
    return changes


def mcp_steps(home: Path, exe: str) -> list[tuple]:
    """(tool, what adds the MCP server to it) for each installed tool that Titrate can connect."""
    steps = []
    if _uses_claude_mcp(home):
        steps.append(("Claude Code", lambda: claude_mcp("add", exe)))
    if _uses_codex_mcp(home):
        steps.append(("Codex", lambda: codex_mcp("add", codex_dir(home) / "config.toml", exe)))
    return steps + [(t["tool"], lambda t=t: add_json_mcp(t)) for t in mcp_targets(home, exe) if t["folder"].exists()]


def connectable(home: Path) -> list[str]:
    """The AI tools that can be connected now. Others may be here too, but were never opened or need something more."""
    return ["Claude Code"] * claude_dir(home).exists() + [tool for tool, _ in mcp_steps(home, "titrate") if tool != "Claude Code"]


def connect(home: Path, exe: str, tool: str) -> list[dict]:
    """Add the MCP server to one tool, and to Claude Code its hooks too; empty when it is not one Titrate can connect here."""
    steps = [step for step in mcp_steps(home, exe) if step[0] == tool]
    if tool == "Claude Code" and claude_dir(home).exists():
        from . import coord, gate

        before = _taken_out(tool, "events")
        wanted = [*([PROMPT] if before is None or PROMPT in before else []),
                  *(FEATURES["coord"][0] if coord.enabled() else ()), *(FEATURES["gate"][0] if gate.enabled() else ())]
        # what a switch turned on or off since then counts, not what was there
        wanted += [h for h in before or () if h in CLAUDE_HOOKS and h not in wanted
                   and not h.endswith((":coord", ":gate"))]
        if not steps and not wanted:   # hints were off, but there is nothing else to connect
            wanted = [PROMPT]
        steps += [(tool, lambda h=h: add_claude_hook(home, exe, h)) for h in wanted]
    names = _taken_out(tool, "agents")
    if steps and names:
        from .agents import discover

        steps += [(tool, lambda d=folder, a=agent: add_agent(tool, d, a)) for t, folder in agent_targets(home) if t == tool
                  for agent in discover() if agent.name in names]
    return _apply(steps)


def _taken_out_file() -> Path:
    return config.config_dir() / "disconnected.json"


def _taken_out(tool: str, kind: str) -> list[str] | None:
    """The Claude Code hooks ("events") or the agents a disconnect took out of a tool, so that connecting it brings them back.
    None when nothing is known about it."""
    was = (_read_json(_taken_out_file())[0] or {}).get(tool)
    names = was.get(kind) if isinstance(was, dict) else None
    return [n for n in names if isinstance(n, str)] if isinstance(names, list) else None


def _remember(tool: str, was: dict) -> None:
    config.write_atomic(_taken_out_file(), json.dumps({**(_read_json(_taken_out_file())[0] or {}), tool: was}, indent=2))


def keep_hints_off() -> None:
    """The user turned the hints off, so connecting Claude Code must not bring them back."""
    _remember("Claude Code", {"events": [], "agents": _taken_out("Claude Code", "agents") or []})


def add_feature(home: Path, exe: str, name: str) -> list[dict]:
    """Add the Claude Code hooks one optional feature needs."""
    return _apply([("Claude Code", lambda h=h: add_claude_hook(home, exe, h)) for h in FEATURES[name][0]]
                  if claude_dir(home).exists() else [])


def add_agents(home: Path, agents: list) -> list[dict]:
    return _apply([(tool, lambda t=tool, d=folder, a=agent: add_agent(t, d, a))
                   for tool, folder in agent_targets(home) for agent in agents])


def _apply(steps: list[tuple]) -> list[dict]:
    changes = []
    for tool, step in steps:
        try:
            change = step()
        except Exception as exc:   # one tool's odd settings must not stop the others or lose the record
            change = {"tool": tool, "kind": "error", "status": "skipped", "reason": f"{type(exc).__name__}: {exc}"}
        _record(change)
        changes.append(change)
    return changes


def connected(changes: list[dict]) -> list[str]:
    """The AI tools that these changes left connected."""
    return list(dict.fromkeys(c["tool"] for c in changes if c.get("kind") != "agent" and c["status"] in WORKS))


def report_lines(changes: list[dict]) -> list[str]:
    """What install did: one line for each AI tool, the number of agents, and in full whatever did not go as planned."""
    lines, counted = [], {}
    for tool in connected(changes):
        new = any(c["tool"] == tool and c.get("kind") != "agent" and c["status"] in ("added", "updated") for c in changes)
        lines.append(f"{tool}: {'connected' if new else 'connected already'}")
    for change in changes:
        if change.get("kind") == "agent" and not change.get("reason"):
            counted[(change["tool"], change["status"])] = counted.get((change["tool"], change["status"]), 0) + 1
            continue
        if change["status"] in WORKS and not change.get("reason") and not change.get("paste"):
            continue
        what = change.get("event") or (Path(change["file"]).stem if change.get("kind") == "agent" else None)
        line = f"{change['tool']} ({' '.join(filter(None, (change['kind'], what)))}): {change['status']}"
        lines.append(line + (f", {change['reason']}" if change.get("reason") else ""))
        if change.get("paste"):
            lines.append(f"  Add this to {change['file']} yourself: {change['paste']}")
    lines += [f"{tool} ({n} agent{'s' * (n != 1)}): {status}" for (tool, status), n in counted.items()]
    return lines

def second_brain_connections(home: Path) -> list[str]:
    """Where the second brain is connected as a program of its own. With Titrate's memory on as well, notes and tools
    would come twice there."""
    from second_brain.connect import connections

    try:
        return [place for place, on in connections(home).items() if on]
    except Exception:   # only for advice
        return []


TWICE = ("Titrate Second Brain is connected here on its own too ({}), so notes and tools come twice. Keep one: "
         "`titrate memory off`, or `second-brain uninstall --keep-data`.")


def _delete_data(delete_notes: bool) -> list[str]:
    """Delete Titrate's own folder, except memory notes unless delete_notes. Notes outside it are never deleted."""
    from second_brain.connect import _remove_tree, memory_folders


    own = config.config_dir()
    folders = memory_folders()
    from .skills import mine_dir

    # The user's own skills and agents are kept like their notes, but always: nothing here can recreate them.
    notes = [f for f, _, inside in folders if inside] + [mine_dir().resolve()]

    def holds_notes(child: Path) -> bool:
        r = child.resolve()
        return any(r == n or n.is_relative_to(r) or r.is_relative_to(n) for n in notes)

    for child in list(own.iterdir()) if own.is_dir() else []:
        if holds_notes(child):
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            with contextlib.suppress(OSError):
                child.unlink()
    left = [c for c in (own.iterdir() if own.is_dir() else []) if not holds_notes(c)]
    report = [f"Could not delete {', '.join(display_path(c) for c in left)}" if left
              else "Deleted your Titrate settings and data"]
    for folder, count, inside in folders:
        where = display_path(folder)
        if inside and not count and _only_indexes(folder):
            if failed := _remove_tree(folder):
                report.append(f"Could not delete {where}, because a program still uses {display_path(failed[0])}. Close your AI tools and "
                              "run this again")
        elif not delete_notes:
            report.append(f"Kept your {count} note{'s' * (count != 1)} in {where}; delete that folder yourself if you no longer want them")
        elif not inside:
            report.append(f"Did not delete your {count} note{'s' * (count != 1)} in {where}: it is outside Titrate's own folder, so delete"
                          " it yourself if you no longer want them")
        elif mine_dir().resolve().is_relative_to(folder.resolve()):
            report.append(f"Did not delete your {count} note{'s' * (count != 1)} in {where}: that folder also holds your own skills "
                          "and agents, so delete what you no longer want yourself")
        else:
            failed = _remove_tree(folder)
            report.append(f"Could not delete {len(failed)} files or folders in {where}, such as {display_path(failed[0])}"
                          if failed else f"Deleted your {count} note{'s' * (count != 1)} in {where}")
    if mine_dir().is_dir() and any(mine_dir().rglob("*.md")):
        report.append(f"Kept your own skills and agents in {display_path(mine_dir())}; delete that folder yourself if you "
                      "no longer want them")
    with contextlib.suppress(OSError):
        own.rmdir()   # only once nothing is left in it
    return report


def _only_indexes(folder: Path) -> bool:
    """Whether a notes folder holds nothing but the index and lock files of the second brain; not when it cannot be read."""
    def stop(error: OSError) -> None:
        raise error

    try:
        return all(not (Path(root) / name).is_symlink() and (name in folders or OWN_INDEX.fullmatch(name))
                   for root, folders, names in os.walk(folder, onerror=stop) for name in [*folders, *names])
    except OSError:
        return False


def undo(change: dict) -> str:
    """Take back one recorded change; what came of it, which is in DONE when nothing of it is left."""
    try:
        if change.get("kind") == "hook":
            event = change.get("event", PROMPT)
            outcome = (remove_claude_hook(Path(change["file"]), event) if event in CLAUDE_HOOKS
                       else f"this version cannot remove a {event} hook")
        elif change.get("kind") == "agent":
            outcome = remove_agent(Path(change["file"]), change.get("sha256"))
        elif change.get("kind") == "mcp":
            outcome = remove_json_mcp(Path(change["file"]), change["keys"], change.get("entry"))
        elif change.get("kind") == "mcp-cli":
            if change.get("tool") == "Codex":
                result = codex_mcp("remove", Path(change["file"]))
            else:
                result = claude_mcp("remove")
            outcome = result["status"] if result["status"] in DONE else result.get("reason") or "not removed"
        else:
            outcome = "nothing to remove"
    except Exception as exc:
        outcome = f"{type(exc).__name__}: {exc}"
    return outcome


def disconnect(tool: str) -> list[str] | None:
    """Undo what Titrate added to one tool, and nothing else; the reasons for what is left, or None when Titrate added nothing."""
    changes = config.load_manifest().get("changes", [])
    ours = [c for c in changes if c.get("tool") == tool]
    if not ours:
        return None
    was = {"events": [c.get("event", PROMPT) for c in ours if c.get("kind") == "hook"],
           "agents": [Path(c["file"]).stem for c in ours if c.get("kind") == "agent" and c.get("file")]}
    _remember(tool, was)
    outcomes = [(c, undo(c)) for c in ours]
    left = [c for c, outcome in outcomes if outcome not in DONE]
    config.save_manifest({"changes": [c for c in changes if c.get("tool") != tool or c in left]})
    return [f"{display_path(c.get('file', tool))} {outcome}" for c, outcome in outcomes if outcome not in DONE]


def uninstall(delete_data: bool, delete_notes: bool = False) -> list[str]:
    """Undo every recorded change, keeping a record of any that could not be undone.

    delete_data deletes the settings too, but memory notes only with delete_notes, and never outside Titrate's folder.
    """
    from .router import cache_dir

    report, left = [], []
    for change in config.load_manifest().get("changes", []):
        outcome = undo(change)
        report.append(f"{change.get('tool')} ({change.get('kind')}): {outcome}")
        if outcome not in DONE:
            left.append(change)
    shutil.rmtree(cache_dir(), ignore_errors=True)
    if left:
        config.save_manifest({"changes": left})
        report.append(f"Could not remove {len(left)} entries; fix the files named above and run uninstall again")
    else:
        config.manifest_path().unlink(missing_ok=True)
        shutil.rmtree(config.backups_dir(), ignore_errors=True)
    if delete_data and left:
        report.append(f"Did not delete your settings yet, so a later uninstall can finish: {config.settings_path()}")
    elif delete_data:
        report += _delete_data(delete_notes)
    else:
        report.append(f"Kept your settings in {config.settings_path()}")
    return report
