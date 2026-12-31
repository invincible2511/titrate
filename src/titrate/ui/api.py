"""What the dashboard asks and changes. Each answer is plain data; nothing here runs a command that the page names."""

from __future__ import annotations

import contextlib
import os
import threading
import time
from pathlib import Path

from second_brain.ui.server import Page, Refused
from second_brain.ui.server import text as _text

import titrate

from .. import config, coord, gate, install, pressure
from ..router import display_path, plain_path

DEFAULT_BUDGET = 2000
LOG_ENTRIES = 1000
MAX_REQUEST = 4000   # characters of a request to try, as many as the router looks at
PAGE = Page("Titrate", "titrate dashboard", 8767, "ui.json", (Path(__file__).with_name("static"),))
NOTES = [("GET", "/api/notes"), ("GET", "/api/note"), ("GET", "/api/forgotten"),
         *(("POST", f"/api/note/{work}") for work in ("add", "edit", "restore", "forget", "put_back"))]
LATER = "Your AI tools pick this up the next time they start."


def _flag(data: dict, name: str) -> bool:
    if not isinstance(data.get(name), bool):
        raise Refused(f"{name} must be true or false")
    return data[name]


class Api:
    def __init__(self, folder: Path) -> None:
        root = coord.project_root(folder)
        self.home, self.start = Path.home(), {"key": coord.project_key(root), "name": root.name or str(root)}
        self.is_project = (root / ".git").exists()
        self.costs: dict[tuple, int | None] = {}
        self.catalog = self.examples = self.notes = None
        self.state = titrate.__version__   # an open dashboard of another version is replaced
        self.lock = threading.Lock()   # for what is measured or loaded once, and for changes to the settings
        self.routes = {
            ("GET", "/api/state"): self.now, ("GET", "/api/log"): self.log, ("GET", "/api/settings"): self.settings,
            ("GET", "/api/skills"): self.skills, ("GET", "/api/skill"): self.skill, ("GET", "/api/own"): self.own,
            ("POST", "/api/pause"): self.pause, ("POST", "/api/stop-session"): self.stop, ("POST", "/api/free"): self.free, ("POST", "/api/purge"): self.purge,
            ("POST", "/api/allow"): self.allow, ("POST", "/api/route"): self.route, ("POST", "/api/packs"): self.packs,
            ("POST", "/api/feature"): self.feature, ("POST", "/api/limit"): self.limit,
            ("POST", "/api/connect"): self.connect, ("POST", "/api/disconnect"): self.disconnect, ("POST", "/api/save"): self.save, ("POST", "/api/try"): self.attempt,
            ("POST", "/api/share-agent"): self.share_agent,
            **{route: self._of_notes(route) for route in NOTES},
        }

    def warm(self) -> None:
        """Do the slow first work while the page is still opening."""
        with contextlib.suppress(Exception):   # whatever is wrong is said when the page asks
            self.settings({})
            self._examples()

    # sessions

    def _project(self, data: dict) -> str:
        """The key of the project the page names, as long as Titrate knows it already."""
        key = _text(data, "project", 1000)
        if key != self.start["key"] and key not in coord.overview()["projects"]:
            raise Refused("Titrate does not know this project.", 404)
        return key

    def _choose(self, wanted: str) -> tuple[str, dict]:
        """The project to show, by default the one the dashboard was started in, and every project there is."""
        found = coord.overview()["projects"]
        if self.is_project or not found:
            found.setdefault(self.start["key"], {"name": self.start["name"], "sessions": 0, "wants": 0})
        if wanted in found:
            return wanted, found
        here = self.start["key"]
        return here if here in found else max(found, key=lambda k: found[k]["sessions"]), found

    def now(self, data: dict) -> dict:
        try:
            key, projects = self._choose(_text(data, "project", 1000))
            now, problem = coord.overview(key), None
        except (coord.CoordError, OSError) as exc:
            key, projects = self.start["key"], {self.start["key"]: {"name": self.start["name"], "sessions": 0, "wants": 0}}
            now, problem = {"sessions": [], "wants": [], "paused": False, "stopped": [], "unread": 0, "labels": {}}, str(exc)
        listed = sorted(({"key": k, **p} for k, p in projects.items()), key=lambda p: (-p["sessions"], p["name"].lower()))
        mark = None
        with contextlib.suppress(OSError):
            st = (coord.state_dir() / "log.jsonl").stat()
            mark = f"{st.st_mtime_ns}-{st.st_size}"
        return {**now, "now": time.time(), "version": titrate.__version__, "project": key, "projects": listed,
                "coord": coord.enabled(), "problem": problem, "log": mark, "machine": self._machine()}

    def _machine(self) -> dict:
        out: dict = {"gate": gate.enabled(), "held": []}
        try:
            out |= pressure.memory()
            out |= {k: v for k, v in gate.report().items() if k in ("heavy_running", "heavy_limit")}
            out["held"] = gate.held_back() if out["gate"] else []
        except Exception as exc:   # this system cannot say; the rest of the page still can
            out["problem"] = str(exc) or type(exc).__name__
        return out

    def log(self, data: dict) -> dict:
        try:
            entries = coord.log(self._project(data), LOG_ENTRIES)
            return {"entries": entries, "labels": coord.labels(entries)}
        except coord.CoordError as exc:
            raise Refused(str(exc)) from exc

    def _coord(self, fn, *args) -> dict:
        try:
            fn(*args)
        except coord.CoordError as exc:
            raise Refused(str(exc), 409) from exc
        return {"ok": True}

    def pause(self, data: dict) -> dict:
        return self._coord(coord.pause if _flag(data, "on") else coord.resume, self._project(data))

    def stop(self, data: dict) -> dict:
        return self._coord(coord.stop, self._project(data), _text(data, "name"))

    def purge(self, data: dict) -> dict:
        return self._coord(coord.purge, self._project(data), _text(data, "name"))

    def free(self, data: dict) -> dict:
        return self._coord(coord.free, self._project(data), _text(data, "name"), _text(data, "path", coord.MAX_PATH))

    def allow(self, data: dict) -> dict:
        if not gate.allow(_text(data, "id")):
            raise Refused("That command is no longer waiting.", 409)
        return {"ok": True}

    # skills

    def _library(self):
        from ..catalog import Catalog

        with self.lock:
            if self.catalog is None:
                self.catalog = Catalog(packs=[])   # only its skills are used, and those are always all of them
            else:
                self.catalog._refresh()
            return self.catalog

    def _examples(self) -> dict[str, list[str]]:
        """The library's example requests, which do not change while this runs."""
        from ..router import load_examples
        from ..skills import content_root

        with self.lock:
            if self.examples is None:
                self.examples = load_examples(content_root())
            return self.examples

    def skills(self, data: dict) -> dict:
        from ..agents import _read_agents
        from ..project import find_project, read_project
        from ..skills import CURATED, MINE, content_root, mine_skills, roles

        found = list(self._library().skills.values())
        shipped = {p.stem for p in (content_root() / "agents").glob("*.md")}
        agents, problems = _read_agents(_mine() / "agents", shipped)
        problems = mine_skills({s.name for s in found if s.group != MINE})[1] + problems
        titles = {r["id"]: r.get("title", r["id"]) for r in roles()} | {CURATED: "Curated developer skills"}
        chosen = config.chosen_packs()
        packs = [{"id": g, "name": titles[g], "skills": sum(s.group == g for s in found), "on": chosen is None or g in chosen}
                 for g in titles]
        file = find_project(Path(self._project(data))) if data.get("project") else None
        own = [{"kind": "skill", "name": s.name, "summary": s.summary} for s in found if s.group == MINE]
        own += [{"kind": "agent", "name": a.name, "summary": a.summary} for a in agents]
        return {"packs": [p for p in packs if p["skills"]],
                "skills": [{"name": s.name, "group": s.group, "summary": s.summary} for s in found],
                "own": own, "problems": [{"file": display_path(p), "reason": why} for p, why in problems],
                "project_packs": (read_project(file).get("packs") if file else None) or None}

    def skill(self, data: dict) -> dict:
        from ..skills import split_front_matter

        library, name = self._library(), _text(data, "name")
        try:
            body = split_front_matter(library.read(name))[1]
        except (LookupError, PermissionError, OSError, ValueError) as exc:
            raise Refused(str(exc), 404) from exc
        found = library.skills[name]
        return {"name": name, "group": found.group, "description": found.description, "body": body.strip(),
                "files": library.files(name), "file": plain_path(found.path / "SKILL.md")}

    def route(self, data: dict) -> dict:
        """What Burette would suggest for a request, which stays on this machine."""
        from ..project import effective_packs
        from ..router import candidates, load_index, suggest

        request = _text(data, "request", MAX_REQUEST)
        index = load_index(packs=effective_packs(Path(self._project(data))))
        found, sure = suggest(index, request)
        hits, possible = (found, []) if sure else ([], found)
        short = not found and _short(request)   # then even the nearest skill is only a guess
        near = [] if short or possible else [h for h in candidates(index, request, 4) if h.name not in {x.name for x in hits}][:3]
        return {"hits": [{"name": h.name, "summary": h.summary} for h in hits],
                "possible": [{"name": h.name, "summary": h.summary} for h in possible],
                "near": [{"name": h.name, "summary": h.summary} for h in near], "short": short}

    def packs(self, data: dict) -> dict:
        from ..project import ProjectError, edit_project
        from ..router import write_atomic
        from ..skills import CURATED, roles

        pack, on, known = _text(data, "id"), _flag(data, "on"), [r["id"] for r in roles()] + [CURATED]
        if pack not in known:
            raise Refused("Choose from the packs that are listed.")
        path = config.settings_path()
        with self.lock:
            try:
                config.load_settings(strict=True)
                chosen = config.chosen_packs()
                value = [p for p in known if (on if p == pack else chosen is None or p in chosen)]
                value = None if value == known else value
                old = path.read_bytes().decode("utf-8") if path.exists() else config.render_settings({})
                path.parent.mkdir(parents=True, exist_ok=True)
                write_atomic(path, edit_project(old, {"packs": value}), newline="")
            except (config.SettingsError, ProjectError, OSError, UnicodeDecodeError) as exc:
                raise Refused(str(exc), 409) from exc
        return {"ok": True}

    def own(self, data: dict) -> dict:
        from .. import new

        try:
            return new.read(_text(data, "kind"), _text(data, "name"))
        except new.NewError as exc:
            raise Refused(str(exc), 404) from exc

    def _draft(self, data: dict) -> dict:
        lists = {k: data.get(k, []) for k in ("examples", "tools")}
        if any(not isinstance(v, list) or len(v) > 50 or any(not isinstance(x, str) for x in v) for v in lists.values()):
            raise Refused("examples and tools must be lists of text")
        return {"kind": _text(data, "kind"), "name": _text(data, "name"), "description": _text(data, "description", 2000), **lists}

    def save(self, data: dict) -> dict:
        from .. import new

        seen = data.get("seen")
        try:
            new.save(**self._draft(data), body=_text(data, "body", 200_000), seen=seen if isinstance(seen, str) else None)
        except new.Changed as exc:
            raise Refused(str(exc), 409) from exc
        except new.NewError as exc:
            raise Refused(str(exc)) from exc
        return self.own(data)

    def attempt(self, data: dict) -> dict:
        """Whether a skill would load for a request, as it is written now and before it is saved."""
        from ..router import build_index, load_examples, route
        from ..skills import MINE, SkillInfo

        draft, request = self._draft(data), _text(data, "request", MAX_REQUEST)
        name = draft["name"] or "new-skill"
        skills = [s for s in self._library().skills.values() if s.name != name]
        skills.append(SkillInfo(name, " ".join(draft["description"].split()), MINE, Path(name)))
        examples = {**load_examples(_mine(), mine=True), **self._examples(), name: draft["examples"]}
        hits = [h.name for h in route(build_index(skills, examples), request)]
        return {"loads": name in hits, "instead": [h for h in hits if h != name], "short": _short(request)}

    def share_agent(self, data: dict) -> dict:
        """Give one of the user's own agents to the AI tools that support agents."""
        from ..agents import discover

        name = _text(data, "name")
        agent = next((a for a in discover(mine=True) if a.name == name and a.path.is_relative_to(_mine())), None)
        if agent is None:
            raise Refused(f"You have no agent called {name}.", 404)
        with self.lock:
            return _outcome(install.add_agents(self.home, [agent]), "No AI tool that supports agents was found here.")

    # notes

    def _of_notes(self, route: tuple[str, str]):
        """The same answer as in the notes window of the second brain, with the settings as they are now."""
        def answer(data: dict) -> dict:
            from second_brain.settings import load
            from second_brain.ui.api import NotesApi, state

            try:
                cfg = load(config.load_settings(strict=True))
            except (config.SettingsError, ValueError) as exc:
                raise Refused(f"Memory cannot start with your settings: {exc}", 409) from exc
            if not cfg.enabled:
                raise Refused("Memory is off, so your notes are not open here.", 409)
            with self.lock:
                if self.notes is None or self.notes.state != state(cfg):
                    self.notes = NotesApi(cfg)
                notes = self.notes
            return notes.routes[route](data)
        return answer

    # settings

    @staticmethod
    def _agents(library: list) -> list[dict]:
        """The library's agents that Titrate gave to AI tools; the user's own are shared one by one on the Skills page."""
        names = {a.name for a in library}
        return [c for c in config.load_manifest().get("changes", [])
                if c.get("kind") == "agent" and Path(str(c.get("file"))).stem in names]

    def _tokens(self, memory: bool, ladder: bool, coord_on: bool) -> int | None:
        from ..doctor import mcp_tokens

        key = (memory, ladder, coord_on)
        with self.lock:
            if key not in self.costs:
                self.costs[key] = mcp_tokens(memory=memory, ladder=ladder, coord=coord_on)
            return self.costs[key]

    def settings(self, data: dict) -> dict:
        from ..agents import discover
        from ..agents import listing_tokens as agent_tokens
        from ..doctor import compact_tokens, detect_connections, detect_tools, hint_tokens, listing_tokens
        from ..ladder import config as ladder_config
        from ..skills import MINE

        saved, found = config.load_settings(), detect_connections(self.home)
        plugin = found["Claude Code plugin"]
        memory = isinstance(saved.get("memory"), dict) and saved["memory"].get("enabled") is True
        ladder, together = ladder_config()[0] is not None, coord.enabled()
        base = self._tokens(False, False, False)

        def adds(**one: bool) -> int:
            return (self._tokens(**{"memory": False, "ladder": False, "coord_on": False, **one}) or base or 0) - (base or 0)

        library = [s for s in self._library().skills.values() if s.group != MINE]
        features = [
            {"id": "skills", "on": True, "tokens": base or 0},
            {"id": "hints", "on": plugin or found["Claude Code hook"], "tokens": 0, "each": hint_tokens(library), "fixed": plugin},
            {"id": "memory", "on": memory, "tokens": adds(memory=True)},
            {"id": "coord", "on": together, "tokens": adds(coord_on=True),
             "missing": together and not found["Claude Code coord hooks"]},
            {"id": "gate", "on": gate.enabled(), "tokens": 0, "missing": gate.enabled() and not found["Claude Code gate hooks"]},
            {"id": "compact", "on": found["Claude Code compaction hook"], "tokens": 0, "each": compact_tokens()},
        ]
        if install.agent_targets(self.home):
            agents = discover(mine=False)
            given: dict[str, set] = {}   # each AI tool lists its own agents to its sessions, so the longest list counts
            for change in self._agents(agents):
                given.setdefault(change["tool"], set()).add(Path(change["file"]).stem)
            features.append({"id": "agents", "on": bool(given), "tokens": max(
                (agent_tokens([a for a in agents if a.name in names]) for names in given.values()), default=agent_tokens(agents))})
        if ladder:
            features.append({"id": "ladder", "on": True, "tokens": adds(ladder=True)})
        ours = {c.get("tool") for c in config.load_manifest().get("changes", [])}
        can = {tool for tool, _ in install.mcp_steps(self.home, "titrate")}
        tools = []
        for tool in (t["tool"] for t in detect_tools(self.home)):
            entry = "VS Code (Copilot)" if tool == "VS Code" else tool
            on = found.get(f"{entry} MCP", False) or tool == "Claude Code" and any(
                there for name, there in found.items() if name == "Claude Code plugin" or name.startswith("Claude Code") and "hook" in name)
            tools.append({"id": entry, "name": tool, "on": on, "can": entry in can, "ours": entry in ours})
        table = saved.get("ui") if isinstance(saved.get("ui"), dict) else {}
        budget, heavy = table.get("budget"), gate.settings_table().get("heavy")
        total = 0
        with contextlib.suppress(Exception):
            total = pressure.memory()["total"]
        return {"features": features, "measured": base is not None, "tools": tools,
                "all_skills": listing_tokens(library), "skills": len(library),
                "budget": budget if isinstance(budget, int) and not isinstance(budget, bool) and budget > 0 else DEFAULT_BUDGET,
                "heavy": gate.heavy_limit(total), "heavy_chosen": isinstance(heavy, int) and not isinstance(heavy, bool),
                "file": display_path(config.settings_path()), "processors": os.cpu_count() or 1}

    def _change(self, table: str, key: str, value: bool | int) -> None:
        try:
            config.change(table, key, value)
        except config.SettingsError as exc:
            raise Refused(str(exc), 409) from exc

    def feature(self, data: dict) -> dict:
        name, on = _text(data, "id"), _flag(data, "on")
        with self.lock:
            if name == "memory":
                return self._memory(on)
            if name in ("coord", "gate"):
                self._change(name, "enabled", on)
                note = self._hooks(name) if on else ""
                return {"ok": True, "note": note or (LATER if name == "coord" else ""), "warn": bool(note)}
            if name in ("compact", "hints"):
                if on:
                    note = self._hooks(name)
                    if note:
                        raise Refused(note, 409)
                else:
                    self._take_out(install.FEATURES[name][0])
                    if name == "hints":
                        install.keep_hints_off()
                return {"ok": True, "note": ""}
            if name == "agents":
                return self._share_library(on)
        raise Refused("This cannot be turned on or off here.")

    def _memory(self, on: bool) -> dict:
        from second_brain.settings import load

        saved = config.load_settings()
        if on:
            try:
                table = saved.get("memory", {})
                load({**saved, "memory": {**(table if isinstance(table, dict) else {}), "enabled": True}})
            except Exception as exc:
                raise Refused(f"Memory cannot start with your settings: {exc}", 409) from exc
        self._change("memory", "enabled", on)
        twice = install.second_brain_connections(self.home) if on else []
        if twice:
            return {"ok": True, "note": install.TWICE.format(", ".join(twice)), "warn": True}
        return {"ok": True, "note": LATER if on else "Your notes stay where they are."}

    def _hooks(self, name: str) -> str:
        """Add the Claude Code hooks a feature needs, or say why that did not work."""
        if not install.claude_dir(self.home).exists():
            return "Claude Code was not found here, so only other AI tools take part." if name == "coord" else (
                "This works through Claude Code, which was not found here.")
        exe, reason = install.find_executable()
        if not exe:
            return f"The Claude Code part could not be added: {reason}"
        try:
            _outcome(install.add_feature(self.home, exe, name), "")
        except Refused as exc:
            return f"The Claude Code part could not be added: {exc}"
        return ""

    def _take_out(self, events: tuple[str, ...]) -> None:
        path = install.claude_dir(self.home) / "settings.json"
        for event in events:
            outcome = install.remove_claude_hook(path, event)
            if outcome not in install.DONE:
                raise Refused(f"{display_path(path)} {outcome}", 409)
        self._forget([c for c in config.load_manifest()["changes"] if c.get("kind") == "hook" and c.get("file") == str(path)
                      and c.get("event", install.PROMPT) in events])

    def _forget(self, gone: list[dict]) -> None:
        manifest = config.load_manifest()
        manifest["changes"] = [c for c in manifest["changes"] if c not in gone]
        config.save_manifest(manifest)

    def _share_library(self, on: bool) -> dict:
        from ..agents import discover

        if on:
            changes = install.add_agents(self.home, discover(mine=False))
            left = [c for c in changes if c.get("status") == "skipped"]
            if not changes or len(left) == len(changes):
                return _outcome(changes, "No AI tool that supports agents was found here.")
            return {"ok": True, "note": f"{len(left)} were left out, because you have agents with those names." if left else LATER,
                    "warn": bool(left)}
        done = [(c, install.undo(c)) for c in self._agents(discover(mine=False))]
        self._forget([c for c, outcome in done if outcome in install.DONE])
        left = [f"{display_path(c['file'])}: {outcome}" for c, outcome in done if outcome not in install.DONE]
        if left:
            raise Refused(f"{len(left)} could not be removed. {left[0]}", 409)
        kept = sum(outcome == install.KEPT for _, outcome in done)
        return {"ok": True, "note": f"{kept} that you changed stay where they are." if kept else ""}

    def limit(self, data: dict) -> dict:
        name, value = _text(data, "id"), data.get("value")
        table, most = {"budget": ("ui", 1_000_000), "heavy": ("gate", 64)}.get(name, ("", 0))
        if not table or not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= most:
            raise Refused(f"Choose a whole number from 1 to {most:,}." if most else "There is no such limit.")
        with self.lock:
            self._change(table, name, value)
        return {"ok": True}

    def connect(self, data: dict) -> dict:
        tool = _text(data, "tool")
        exe, reason = install.find_executable()
        if not exe:
            raise Refused(reason[0].upper() + reason[1:], 409)
        with self.lock:
            return _outcome(install.connect(self.home, exe, tool), f"{tool} cannot be connected from here.")

    def disconnect(self, data: dict) -> dict:
        tool = _text(data, "tool")
        with self.lock:
            left = install.disconnect(tool)
        if left is None:
            raise Refused(f"Titrate did not connect {tool} itself, so take it out in that tool's own settings.", 409)
        if left:
            raise Refused("Not everything could be taken out: " + "; ".join(left), 409)
        return {"ok": True}


def _short(request: str) -> bool:
    """Whether a request has too few telling words for the router to be sure of any skill."""
    from ..match import MIN_TERMS, request_text, words

    return len(set(words(request_text(request)))) < MIN_TERMS


def _mine() -> Path:
    from ..skills import mine_dir

    return mine_dir()


def _outcome(changes: list[dict], none: str) -> dict:
    """Refused with the reasons when anything was left undone."""
    if not changes and none:
        raise Refused(none, 409)
    left = [c for c in changes if c.get("status") == "skipped"]
    if left:
        more = f" Add this to {display_path(left[0]['file'])} yourself: {left[0]['paste']}" if left[0].get("paste") else ""
        raise Refused(f"{left[0]['tool']}: {left[0].get('reason', 'not changed')}.{more}", 409)
    return {"ok": True, "tools": sorted({c["tool"] for c in changes})}
