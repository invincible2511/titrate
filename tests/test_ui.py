"""The dashboard: its page, and what its answers and buttons do. Who may talk to the server is tested in the second brain,
whose server this is."""

import functools
import http.client
import json
import re
import threading
from pathlib import Path

import pytest
from second_brain.ui import server, window

from titrate import cli, config, coord, doctor, gate, install, new, skills
from titrate.pressure import GB
from titrate.ui.api import NOTES, PAGE, Api, Refused

STATIC, SHARED = PAGE.folders[0], server.STATIC


measured = functools.lru_cache(doctor.mcp_tokens)   # builds a whole MCP server each time


@pytest.fixture(autouse=True)
def measure_once(monkeypatch):
    monkeypatch.setattr(doctor, "mcp_tokens", measured)


@pytest.fixture
def project(tmp_path):
    (tmp_path / "shop-api" / ".git").mkdir(parents=True)
    return tmp_path / "shop-api"


@pytest.fixture
def api(project):
    return Api(project)


@pytest.fixture
def live(api):
    s = server.Server(PAGE, api, 0)
    thread = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    yield s
    s.shutdown()
    s.server_close()
    thread.join(5)


def ask(s, path, body=None, method=None, **headers):
    """(status, answer, headers) as the page itself would ask, apart from the headers given; None leaves one out."""
    sent = {"Host": f"127.0.0.1:{s.server_port}", "X-Page-Token": s.token, "Content-Type": "application/json",
            **{k.replace("_", "-"): v for k, v in headers.items()}}
    data = None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
    c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=10)
    try:
        c.putrequest(method or ("GET" if body is None else "POST"), path, skip_host=True, skip_accept_encoding=True)
        for k, v in {**sent, **({} if data is None else {"Content-Length": str(len(data))})}.items():
            if v is not None:
                c.putheader(k, v)
        c.endheaders(data)
        answer = c.getresponse()
        raw = answer.read()
        kind = answer.headers.get_content_type()
        return answer.status, json.loads(raw) if kind == "application/json" else raw, answer.headers
    finally:
        c.close()


# who may ask

def test_the_page_and_its_files_are_served_with_strict_headers(live):
    status, page, headers = ask(live, "/", X_Page_Token=None)
    assert status == 200 and b'<div id="app">' in page
    policy = headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "unsafe" not in policy and "http" not in policy
    assert headers["X-Content-Type-Options"] == "nosniff" and headers["X-Frame-Options"] == "DENY"
    for name in re.findall(rb'(?:href|src)="(/[^"]+)"', page):
        assert ask(live, name.decode())[0] == 200


def test_the_page_asks_no_other_site_for_anything():
    for path in STATIC.iterdir():
        if path.suffix in (".html", ".css", ".js"):
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"""(?:src|href|url|from|fetch|import)\s*[=(]?\s*["'`]?(?:https?:)?//(?!/)\w""", text), path.name
            assert "innerHTML" not in text and "dangerouslySet" not in text


def test_every_file_a_script_imports_is_there():
    for path in STATIC.glob("*.js"):
        for name in re.findall(r'from "/([^"]+)"', path.read_text(encoding="utf-8")):
            assert (STATIC / name).is_file() or (SHARED / name).is_file(), f"{path.name} imports {name}"
    for path in STATIC.iterdir():
        assert not (SHARED / path.name).exists(), f"{path.name} would take the place of a shared file"


@pytest.mark.parametrize("token", [None, "", "wrong"])
def test_nothing_is_said_without_the_token(live, token):
    for path in live.api.routes:
        status, answer, _ = ask(live, path[1], {} if path[0] == "POST" else None, X_Page_Token=token)
        assert status == 401 and list(answer) == ["error"]
    assert ask(live, "/api/code", {}, X_Page_Token=token)[0] == 401


@pytest.mark.parametrize("path", ["/../server.py", "/..%2fserver.py", "/LICENSES.txt", "/index.html", "/api/nothing", "//etc/passwd"])
def test_no_other_file_or_answer_is_reachable(live, path):
    assert ask(live, path)[0] == 404


# the command

@pytest.fixture
def no_timer(monkeypatch):
    """The timer that ends an unused dashboard would go on in the background, and wake up on another test's clock."""
    monkeypatch.setattr(server.Server, "stop_when_idle", lambda self: None)


def test_the_command_opens_the_page_and_cleans_up(no_timer, project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    shown = []
    monkeypatch.setattr(window, "show", lambda address, app: shown.append((address, app)) or True)
    monkeypatch.setattr(server.Server, "serve_forever", lambda self: shown.append(server._record(PAGE).read_text(encoding="utf-8")))
    assert cli.main(["ui", "--browser"]) == 0
    (address, app), record = shown
    assert "/#enter=" in address and app is False and json.loads(record)["port"] == int(re.search(r":(\d+)/", address)[1])
    assert not server._record(PAGE).exists() and address not in capsys.readouterr().out


def test_the_address_is_printed_when_no_browser_opens(no_timer, project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    monkeypatch.setattr(server.Server, "serve_forever", lambda self: None)
    monkeypatch.setattr(window, "show", lambda *a, **k: pytest.fail("asked not to open") if k else False)
    assert cli.main(["ui", "--no-open"]) == 0
    assert "/#enter=" in capsys.readouterr().out


# sessions

def two(project):
    a, b = coord.join(project, "web", "opencode")["key"], coord.join(project, "claude-7f3a", "claude-code")["key"]
    coord.claim(a, ["src"], 20, "delivery costs")
    coord.claim(b, ["src/cart.py"])
    return a, b


def test_the_state_shows_who_holds_and_who_wants(api, project):
    two(project)
    now = api.now({})
    assert now["project"] == api.start["key"] and now["projects"][0] == {"key": now["project"], "name": "shop-api", "sessions": 2, "wants": 1}
    assert [s["name"] for s in now["sessions"]] == ["claude-7f3a", "web"]
    assert now["sessions"][1]["claims"][0]["path"] == "src" and now["sessions"][1]["claims"][0]["reason"] == "delivery costs"
    want = now["wants"][0]
    assert (want["name"], want["path"], [(h["name"], h["path"]) for h in want["held"]]) == ("claude-7f3a", "src/cart.py", [("web", "src")])


def test_the_state_never_holds_a_key(live, project):
    keys = two(project)
    text = json.dumps([ask(live, "/api/state")[1], ask(live, f"/api/log?project={live.api.start['key']}")[1]])
    assert "key_hash" not in text and not any(k in text or coord._hash(k) in text for k in (*keys, live.token))


def test_releasing_a_file_gives_it_to_whoever_asks_next(api, project):
    a, b = two(project)
    api.free({"project": api.start["key"], "name": "web", "path": "src"})
    now = api.now({})
    assert now["wants"] == [] and len(now["sessions"]) == 2
    assert coord.claim(b, ["src/cart.py"])["claimed"] == ["src/cart.py"]
    with pytest.raises(Refused, match="no longer holds"):
        api.free({"project": api.start["key"], "name": "web", "path": "src"})
    with pytest.raises(Refused):   # one that is not there holds nothing, whatever others hold
        api.free({"project": api.start["key"], "name": "nobody", "path": "src/cart.py"})
    assert [(e["who"], e["action"], e.get("name")) for e in api.log({"project": api.start["key"]})["entries"]][-2:] == [
        ("you", "free", "web"), ("claude-7f3a", "claim", None)]


def test_pause_stop_and_letting_back_in(api, project):
    a, _ = two(project)
    here = {"project": api.start["key"]}
    api.pause({**here, "on": True})
    assert api.now({})["paused"] is True
    api.pause({**here, "on": False})
    api.stop({**here, "name": "web"})
    now = api.now({})
    assert (now["paused"], now["stopped"], [s["name"] for s in now["sessions"]]) == (False, ["web"], ["claude-7f3a"])
    with pytest.raises(Refused, match="no session named"):
        api.stop({**here, "name": "web"})


def test_the_page_can_ask_for_everything_and_stopping_a_session_leaves_the_dashboard_running(live, project):
    kept = {("POST", f"/api/{name}") for name in ("stop", "code", "enter", "hello")}   # the server answers these itself
    assert not kept & set(live.api.routes)
    asked = {(kind.upper(), path) for f in STATIC.glob("*.js")
             for kind, path in re.findall(r'\b(get|post|change)\("(/api/[a-z-]+)"', f.read_text(encoding="utf-8"))}
    assert len(asked) > 15 and {("POST" if kind == "CHANGE" else kind, path) for kind, path in asked} | {("GET", "/api/skills"), ("GET", "/api/settings")} <= set(live.api.routes)
    two(project)
    assert ask(live, "/api/stop-session", {"project": live.api.start["key"], "name": "web"})[0] == 200
    answer = ask(live, "/api/state")
    assert answer[0] == 200 and "web" not in [s["name"] for s in answer[1]["sessions"]]


def test_a_session_is_erased(api, project):
    two(project)
    here = {"project": api.start["key"], "name": "web"}
    api.purge(here)
    assert "web" not in json.dumps([api.now({})["sessions"], api.log(here)["entries"]])
    with pytest.raises(Refused, match="nothing is kept"):
        api.purge(here)


def test_only_projects_that_are_known(api, tmp_path):
    for key in ("c:/windows", str(tmp_path), "../.."):
        with pytest.raises(Refused, match="does not know"):
            api.log({"project": key})
        with pytest.raises(Refused, match="does not know"):
            api.pause({"project": key, "on": True})
    assert api.now({"project": "c:/windows"})["project"] == api.start["key"]


def test_a_project_elsewhere_is_shown_when_this_folder_is_none(tmp_path, project):
    two(project)
    (tmp_path / "loose").mkdir()
    now = Api(tmp_path / "loose").now({})
    assert now["project"] == coord.project_key(project) and [p["name"] for p in now["projects"]] == ["shop-api"]


def test_a_project_whose_folder_is_gone_is_still_the_one_that_is_meant(api, project):
    import shutil

    tree = project / ".claude" / "worktrees" / "one"
    tree.mkdir(parents=True)
    (tree / ".git").write_text("gitdir: x", encoding="utf-8")
    coord.join(tree, "a")
    key = coord.project_key(tree)
    shutil.rmtree(tree)
    api.pause({"project": key, "on": True})
    assert coord.overview(key)["paused"] and not coord.overview(api.start["key"])["paused"]
    api.pause({"project": key, "on": False})
    assert not coord.overview(key)["paused"]
    api.stop({"project": key, "name": "a"})
    assert api.log({"project": key})["entries"][-1]["action"] == "stop"


def test_a_broken_state_is_said_and_the_page_still_works(api, monkeypatch):
    def broken(*_):
        raise coord.CoordError("could not read the coord state")

    monkeypatch.setattr(coord, "overview", broken)
    now = api.now({})
    assert now["problem"] == "could not read the coord state" and now["sessions"] == [] and now["machine"]


def test_one_call_logs_one_clash(project):
    _, b = two(project)
    coord.claim(b, [f"src/f{i}" for i in range(50)])
    entry = [e for e in coord.log(project, 1000) if e["action"] == "clash"][-1]
    assert [e["action"] for e in coord.log(project, 1000)].count("clash") <= 2 and entry["more"] and entry["name"] == "web"


def test_a_want_ends_with_its_session_or_when_the_file_is_free(project):
    a, b = two(project)
    key = coord.project_key(project)
    coord.claim(b, ["src/cart.py"])   # asked again: still one
    assert len(coord.overview(key)["wants"]) == 1 and [e["action"] for e in coord.log(project)].count("clash") == 1
    coord.release(a)
    assert coord.overview(key)["wants"] == []
    coord.claim(a, ["src"])
    coord.claim(b, ["src/cart.py"])
    coord.leave(b)
    assert coord.overview(key)["wants"] == []


def test_the_command_line_log_names_clashes_and_releases(project, monkeypatch, capsys):
    monkeypatch.chdir(project)
    two(project)
    coord.free(project, "web", "src")
    assert cli.main(["coord", "log", "--limit", "2"]) == 0
    assert [line[17:] for line in capsys.readouterr().out.splitlines()] == [
        "claude-7f3a wanted src/cart.py, held by web", "you released src from web"]


# the gate

def test_a_command_held_back_can_be_let_through_once(api, monkeypatch):
    config.save_settings({"gate": {"enabled": True}})
    monkeypatch.setattr(gate, "HOOK_WAIT", 0)
    level = ["critical"]
    monkeypatch.setattr(gate.pressure, "memory", lambda: {"level": level[0], "free": GB, "total": 32 * GB})

    def attempt():
        out = gate.claude_code(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "t", "session_id": "s",
                                           "tool_input": {"command": "npm run build"}}))
        return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else "go"

    assert [attempt(), attempt()] == ["deny", "deny"] and api.now({})["machine"]["held"] == []
    assert attempt() == "deny"
    held = api.now({})["machine"]["held"]
    assert [h["count"] for h in held] == [3] and "npm" not in json.dumps(held)
    api.allow({"id": held[0]["id"]})
    assert api.now({})["machine"]["held"] == []
    assert [attempt(), attempt()] == ["go", "deny"]   # once
    assert [attempt(), attempt(), attempt()] == ["deny", "deny", "ask"] and api.now({})["machine"]["held"]
    gate.claude_code(json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_use_id": "t", "session_id": "s", "duration_ms": 9,
                                 "tool_input": {"command": "npm run build"}}))
    assert api.now({})["machine"]["held"] == []   # the user said yes in Claude Code, so there is nothing left to decide
    with pytest.raises(Refused, match="no longer waiting"):
        api.allow({"id": "made-up"})


# skills

def test_the_library_packs_and_requests(api):
    found = api.skills({"project": api.start["key"]})
    assert len(found["skills"]) >= 120 and all(p["on"] and p["skills"] for p in found["packs"])
    here = {"project": api.start["key"]}
    request = "write a lesson plan about fractions for year 5"
    assert "planning-differentiated-lessons" in [h["name"] for h in api.route({**here, "request": request})["hits"]]
    assert api.route({**here, "request": "thanks"}) == {
        "hits": [], "possible": [], "near": [], "short": True}
    unsure = api.route({**here, "request": "make this SQL query faster"})
    assert "sql-pro" in [h["name"] for h in unsure["hits"] + unsure["possible"]]
    body = api.skill({"name": "drafting-difficult-emails"})
    assert body["body"].startswith("#") and "---" not in body["body"][:5]
    for name in ("nothing", "../roles", ""):
        with pytest.raises(Refused):
            api.skill({"name": name})


def test_packs_are_saved_without_touching_the_rest(api):
    config.settings_path().parent.mkdir(parents=True, exist_ok=True)
    config.settings_path().write_text("# mine\nhook = true\n\n[memory]\nenabled = false   # not yet\n", encoding="utf-8")
    api.packs({"id": "teacher", "on": False})
    text = config.settings_path().read_text(encoding="utf-8")
    assert "# mine" in text and "# not yet" in text and "teacher" not in config.chosen_packs() and "general" in config.chosen_packs()
    assert [p["id"] for p in api.skills({})["packs"] if not p["on"]] == ["teacher"]
    config.settings_path().write_text(text.replace("]\n", "]  # no lessons here\n", 1), encoding="utf-8")
    api.packs({"id": "student", "on": False})   # one at a time, so that two quick changes both count
    assert not {"teacher", "student"} & set(config.chosen_packs()) and "]  # no lessons here" in config.settings_path().read_text(encoding="utf-8")
    api.packs({"id": "teacher", "on": True})
    api.packs({"id": "student", "on": True})
    assert config.chosen_packs() is None
    for wrong in ({"id": "made-up", "on": True}, {"id": "teacher"}, {"id": ["teacher"], "on": True}):
        with pytest.raises(Refused):
            api.packs(wrong)


def test_comments_inside_a_list_of_packs_move_above_it():
    from titrate import project as titrate_toml

    new = titrate_toml.edit_project('packs = [\n  "teacher",  # lessons\n  # and more\n]\nrules = ["agents"]\n', {"packs": ["student"]})
    assert new == '# lessons\n# and more\npacks = ["student"]\nrules = ["agents"]\n'


DRAFT = {"kind": "skill", "name": "brewing-tea", "description": "Brews loose leaf tea. Use when someone asks how to brew oolong tea.",
         "examples": ["how long do I steep oolong tea leaves"], "body": "1. Heat the water.", "seen": None}


def test_an_own_skill_is_tried_saved_and_changed(api):
    request = "how long should I steep loose oolong tea leaves"
    assert api.attempt({**DRAFT, "request": request})["loads"] is True
    assert api.attempt({**DRAFT, "request": "tea"}) == {"loads": False, "instead": [], "short": True}
    assert not list(skills.mine_files())   # trying saves nothing
    made = api.save(DRAFT)
    assert (made["body"], made["examples"]) == ("1. Heat the water.", DRAFT["examples"])
    assert [o["name"] for o in api.skills({})["own"]] == ["brewing-tea"]
    assert [h["name"] for h in api.route({"project": api.start["key"], "request": request})["hits"]] == ["brewing-tea"]
    changed = api.save({**made, "body": "2. Pour.", "examples": []})
    assert changed["body"] == "2. Pour." and changed["seen"] != made["seen"]
    with pytest.raises(Refused, match="changed in another program") as refused:
        api.save({**made, "body": "older"})
    assert refused.value.status == 409 and api.own({"kind": "skill", "name": "brewing-tea"})["body"] == "2. Pour."
    with pytest.raises(Refused, match="already"):
        api.save(DRAFT)


def test_what_the_editor_does_not_show_stays(api):
    new.create("skill", "brewing-tea", "Brews tea.")
    file = skills.mine_dir() / "skills" / "brewing-tea" / "SKILL.md"
    file.write_text('---\nname: "brewing-tea"\n# a comment\ndescription: Brews tea.\nlicense: MIT\n---\n\nOld\n', encoding="utf-8")
    cases = file.with_name("triggers.yml")
    cases.write_text("# why\nshould_trigger:\n  - brew tea\nshould_not_trigger:\n  - brew beer\n", encoding="utf-8")
    api.save({**api.own({"kind": "skill", "name": "brewing-tea"}), "description": 'Brews "green" tea: well.'})
    text = file.read_text(encoding="utf-8")
    assert "# a comment" in text and "license: MIT" in text and skills.split_front_matter(text)[0]["description"] == 'Brews "green" tea: well.'
    assert cases.read_text(encoding="utf-8").startswith("# why")
    api.save({**api.own({"kind": "skill", "name": "brewing-tea"}), "examples": ["steep oolong"]})
    import yaml

    assert yaml.safe_load(cases.read_text(encoding="utf-8")) == {"should_trigger": ["steep oolong"], "should_not_trigger": ["brew beer"]}


def tea(description="description: Brews tea.", cases="should_trigger:\n  - brew tea\n"):
    new.create("skill", "brewing-tea", "Brews tea.")
    file = skills.mine_dir() / "skills" / "brewing-tea" / "SKILL.md"
    file.write_text(f"---\nname: brewing-tea\n# keep\n{description}\nlicense: MIT\n---\n\nOld\n", encoding="utf-8")
    file.with_name("triggers.yml").write_text(cases, encoding="utf-8")
    return file, file.with_name("triggers.yml"), {"kind": "skill", "name": "brewing-tea"}


def test_a_change_to_one_part_leaves_the_others_as_they_were_written(api):
    folded = "description: >\n  Brews loose leaf\n  tea."
    listed = "# why\nshould_trigger:   # asked often\n  - brew tea\n  # the long one\n  - >\n    steep\n    oolong\n  - pour\nshould_not_trigger: [beer]\n"
    file, cases, it = tea(folded, listed)
    api.save({**api.own(it), "body": "New"})
    text = file.read_text(encoding="utf-8")
    assert folded in text and "# keep" in text and text.endswith("New\n") and cases.read_text(encoding="utf-8") == listed
    api.save({**api.own(it), "examples": ["brew tea", "steep oolong", "warm the pot: how"]})
    assert cases.read_text(encoding="utf-8") == listed.replace("- pour", '- "warm the pot: how"')
    api.save({**api.own(it), "description": "Brews it."})
    assert file.read_text(encoding="utf-8").startswith('---\nname: brewing-tea\n# keep\ndescription: "Brews it."\nlicense: MIT\n---')


@pytest.mark.parametrize("cases", ["should_trigger:\n  - fix: the login bug\n", "- brew tea\n", "should_trigger: brew tea\n"])
def test_a_file_with_more_than_the_editor_can_show_is_left_alone(api, cases):
    file, triggers, it = tea(cases=cases)
    before = file.read_bytes(), triggers.read_bytes()
    with pytest.raises(Refused, match="editor"):
        api.own(it)
    with pytest.raises(Refused, match="editor"):
        api.save({**it, "description": "Brews.", "body": "New", "examples": [], "seen": "x"})
    assert (file.read_bytes(), triggers.read_bytes()) == before


@pytest.mark.parametrize("change, why", [
    ({"name": "../../evil"}, "usable name"), ({"name": "Evil"}, "usable name"), ({"name": ""}, "usable name"), ({"name": "checking-ai-output"}, "already"),
    ({"kind": "hook"}, "skill or agent"), ({"description": " "}, "describe"), ({"description": "a\x1b[2J"}, "describe"), ({"body": " "}, "instructions"),
    ({"body": "x" * 200_001}, "up to"), ({"examples": "x"}, "lists"), ({"name": 3}, "text")])
def test_what_cannot_be_saved(api, change, why):
    with pytest.raises(Refused, match=why):
        api.save({**DRAFT, **change})
    assert not (skills.mine_dir() / "skills").exists()


def test_an_own_agent_is_saved_and_given_to_the_ai_tools(api):
    draft = {"kind": "agent", "name": "release-helper", "description": "Checks a release. Use before tagging.", "body": "Check it.", "tools": ["read", "shell"]}
    made = api.save(draft)
    assert made["tools"] == ["read", "shell"]
    with pytest.raises(Refused, match="choose its tools"):
        api.save({**made, "tools": ["everything"]})
    with pytest.raises(Refused, match="No AI tool"):
        api.share_agent({"name": "release-helper"})
    (Path.home() / ".claude").mkdir(parents=True)
    assert api.share_agent({"name": "release-helper"})["tools"] == ["Claude Code"]
    assert "Check it." in (Path.home() / ".claude" / "agents" / "release-helper.md").read_text(encoding="utf-8")
    assert [c["kind"] for c in config.load_manifest()["changes"]] == ["agent"]   # so that uninstall takes it out again


# notes

def test_the_notes_are_those_of_the_second_brain_while_memory_is_on(live):
    from second_brain.settings import load
    from second_brain.ui.api import NotesApi

    status, answer, _ = ask(live, "/api/notes")
    assert status == 409 and "Memory is off" in answer["error"]
    api = live.api
    api.feature({"id": "memory", "on": True})
    assert set(NOTES) == set(NotesApi(load(config.load_settings())).routes)
    made = ask(live, "/api/note/add", {"title": "Deploy on Fridays", "body": "Never.", "project": ""})[1]
    assert [n["title"] for n in ask(live, "/api/notes?q=fridays")[1]["items"]] == ["Deploy on Fridays"]
    assert ask(live, f"/api/note?id={made['id']}")[1]["body"].strip() == "Never."
    ask(live, "/api/note/forget", {"id": made["id"]})
    assert ask(live, "/api/notes")[1]["forgotten"] == 1
    api.feature({"id": "memory", "on": False})
    assert ask(live, "/api/notes")[0] == 409


# settings

@pytest.fixture
def claude(monkeypatch):
    folder = Path.home() / ".claude"
    folder.mkdir(parents=True)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(install, "find_executable", lambda: ("/usr/bin/titrate", ""))
    return folder / "settings.json"


def features(api):
    return {f["id"]: f for f in api.settings({})["features"]}


def test_features_cost_what_doctor_measures(api):
    pytest.importorskip("mcp")
    mcp_tokens, found = measured, features(api)
    assert found["skills"]["tokens"] == mcp_tokens() and found["memory"]["tokens"] == mcp_tokens(memory=True) - mcp_tokens()
    parts = sum(found[name]["tokens"] for name in ("skills", "memory", "coord"))
    assert abs(parts - mcp_tokens(memory=True, coord=True)) <= 2   # each part is rounded up
    assert [i for i, f in found.items() if f["on"]] == ["skills"] and found["hints"]["each"] > 50


@pytest.mark.parametrize("name, event", [("coord", "SessionStart"), ("gate", "PostToolUse"), ("compact", "PreCompact"),
                                         ("hints", "UserPromptSubmit")])
def test_a_feature_turns_on_with_its_hooks_and_off_again(api, claude, name, event):
    api.feature({"id": name, "on": True})
    assert features(api)[name]["on"] is True and not features(api)[name].get("missing")
    assert event in json.loads(claude.read_text(encoding="utf-8"))["hooks"]
    api.feature({"id": name, "on": False})
    assert features(api)[name]["on"] is False
    install.uninstall(delete_data=False)
    assert json.loads(claude.read_text(encoding="utf-8")) == {}


def test_hints_that_were_turned_off_stay_off_when_claude_code_is_connected_again(api, claude, monkeypatch):
    monkeypatch.setattr(install, "mcp_steps", lambda home, exe: [])
    api.feature({"id": "compact", "on": True})
    api.connect({"tool": "Claude Code"})
    api.feature({"id": "hints", "on": False})
    assert next(t for t in api.settings({})["tools"] if t["id"] == "Claude Code")["on"]   # by its other hook
    api.disconnect({"tool": "Claude Code"})
    api.connect({"tool": "Claude Code"})
    assert list(json.loads(claude.read_text(encoding="utf-8"))["hooks"]) == ["PreCompact"]
    api.feature({"id": "compact", "on": False})
    install.keep_hints_off()
    api.connect({"tool": "Claude Code"})   # nothing else is left to connect
    assert list(json.loads(claude.read_text(encoding="utf-8"))["hooks"]) == ["UserPromptSubmit"]


def test_an_agent_that_cannot_be_removed_is_named_and_the_others_go(api, claude, monkeypatch):
    from pathlib import Path as P

    api.feature({"id": "agents", "on": True})
    every, real = features(api)["agents"]["tokens"], P.unlink

    def locked(self, *a, **k):
        if self.name == "debugger.md":
            raise PermissionError("locked")
        return real(self, *a, **k)

    with monkeypatch.context() as m, pytest.raises(Refused, match="1 could not be removed.*debugger"):
        m.setattr(P, "unlink", locked)
        api.feature({"id": "agents", "on": False})
    left = features(api)["agents"]
    assert left["on"] and 0 < left["tokens"] < every / 5
    api.feature({"id": "agents", "on": False})
    assert not features(api)["agents"]["on"] and not list((claude.parent / "agents").glob("*.md"))


def test_the_librarys_agents_come_and_go_but_never_your_own(api, claude):
    from titrate.agents import discover

    folder, names = claude.parent / "agents", {a.name for a in discover(mine=False)}
    first, second = sorted(names)[:2]
    folder.mkdir()
    (folder / f"{first}.md").write_text("mine", encoding="utf-8")
    api.save({"kind": "agent", "name": "release-helper", "description": "Checks a release. Use before tagging.", "body": "Check it.", "tools": ["read"]})
    api.share_agent({"name": "release-helper"})
    assert features(api)["agents"]["on"] is False   # one of your own does not count
    answer = api.feature({"id": "agents", "on": True})
    assert answer["warn"] and answer["note"].startswith("1 were left out") and features(api)["agents"]["on"]
    assert {p.stem for p in folder.glob("*.md")} == names | {"release-helper"}
    (folder / f"{second}.md").write_text("changed by me", encoding="utf-8")
    assert "1 that you changed" in api.feature({"id": "agents", "on": False})["note"]
    assert {p.stem for p in folder.glob("*.md")} == {first, second, "release-helper"} and not features(api)["agents"]["on"]


def test_a_feature_without_claude_code_says_so(api):
    assert "Claude Code was not found" in api.feature({"id": "coord", "on": True})["note"] and coord.enabled()
    assert features(api)["coord"]["missing"] is True
    with pytest.raises(Refused, match="not found here"):
        api.feature({"id": "compact", "on": True})
    for wrong in ({"id": "skills", "on": False}, {"id": "gate"}, {"id": "gate", "on": "yes"}):
        with pytest.raises(Refused):
            api.feature(wrong)


def test_memory_turns_on_only_with_settings_that_work(api):
    api.feature({"id": "memory", "on": True})
    assert config.load_settings()["memory"]["enabled"] is True
    api.feature({"id": "memory", "on": False})
    config.save_settings({"memory": {"data_dir": 3}})
    with pytest.raises(Refused, match="cannot start"):
        api.feature({"id": "memory", "on": True})
    assert "enabled" not in config.load_settings()["memory"]


def test_limits(api):
    api.limit({"id": "budget", "value": 1500})
    api.limit({"id": "heavy", "value": 2})
    now = api.settings({})
    assert (now["budget"], now["heavy"], now["heavy_chosen"]) == (1500, 2, True)
    api.limit({"id": "heavy", "value": 4})
    assert config.load_settings() == {"ui": {"budget": 1500}, "gate": {"heavy": 4}}
    for wrong in (0, 65, "3", 2.5, True, None):
        with pytest.raises(Refused, match="whole number"):
            api.limit({"id": "heavy", "value": wrong})


def test_broken_settings_are_never_overwritten(api):
    config.settings_path().parent.mkdir(parents=True, exist_ok=True)
    config.settings_path().write_text("packs = [", encoding="utf-8")
    for call in (lambda: api.limit({"id": "budget", "value": 5}), lambda: api.packs({"id": "teacher", "on": False}), lambda: api.feature({"id": "gate", "on": True})):
        with pytest.raises(Refused):
            call()
    assert config.settings_path().read_text(encoding="utf-8") == "packs = ["


def test_disconnecting_a_tool_takes_out_only_what_titrate_added(api, monkeypatch):
    pytest.importorskip("mcp")
    own = {"mcpServers": {"mine": {"command": "x"}}}
    for name in (".cursor", ".gemini"):
        (Path.home() / name).mkdir(parents=True)
    (Path.home() / ".cursor" / "mcp.json").write_text(json.dumps(own), encoding="utf-8")
    monkeypatch.setattr(install, "find_executable", lambda: ("/usr/bin/titrate", ""))
    for tool in ("Cursor", "Gemini CLI"):
        api.connect({"tool": tool})
    api.disconnect({"tool": "Cursor"})
    assert json.loads((Path.home() / ".cursor" / "mcp.json").read_text(encoding="utf-8")) == own
    tools = {t["name"]: (t["on"], t["ours"]) for t in api.settings({})["tools"]}   # this computer may have more of them
    assert (tools["Cursor"], tools["Gemini CLI"]) == ((False, False), (True, True))
    with pytest.raises(Refused, match="did not connect Cursor itself"):
        api.disconnect({"tool": "Cursor"})
    (Path.home() / ".gemini" / "settings.json").write_text("// mine", encoding="utf-8")
    with pytest.raises(Refused, match="Not everything"):
        api.disconnect({"tool": "Gemini CLI"})
    assert [c["tool"] for c in config.load_manifest()["changes"]] == ["Gemini CLI"]   # so that a later try can finish


def test_claude_code_comes_back_with_the_hooks_of_what_is_on(api, monkeypatch):
    (Path.home() / ".claude").mkdir(parents=True)
    monkeypatch.setattr(install, "find_executable", lambda: ("/usr/bin/titrate", ""))
    monkeypatch.setattr(install, "mcp_steps", lambda home, exe: [])
    config.save_settings({"coord": {"enabled": True}})
    api.connect({"tool": "Claude Code"})
    hooks = json.loads((Path.home() / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]
    assert {"UserPromptSubmit", "SessionStart", "SessionEnd"} <= set(hooks)
    api.disconnect({"tool": "Claude Code"})
    assert "titrate" not in (Path.home() / ".claude" / "settings.json").read_text(encoding="utf-8")


def test_a_reconnected_claude_code_has_its_optional_hooks_and_agents_again(api, monkeypatch):
    from titrate.agents import discover

    folder = Path.home() / ".claude"
    folder.mkdir(parents=True)
    monkeypatch.setattr(install, "find_executable", lambda: ("/usr/bin/titrate", ""))
    monkeypatch.setattr(install, "mcp_steps", lambda home, exe: [])
    agent = discover()[0]
    install.install(Path.home(), "/usr/bin/titrate", hook=True, mcp=False, packs=None, features=("compact", "coord"), agents=[agent])
    api.disconnect({"tool": "Claude Code"})
    assert not list((folder / "agents").glob("*.md"))
    config.save_settings({"coord": {"enabled": False}})
    api.connect({"tool": "Claude Code"})
    hooks = json.loads((folder / "settings.json").read_text(encoding="utf-8"))["hooks"]
    assert "PreCompact" in hooks and "SessionStart" not in hooks   # sharing was turned off in between
    assert [p.stem for p in (folder / "agents").glob("*.md")] == [agent.name]


def test_connecting_one_tool_leaves_the_others_alone(api, monkeypatch):
    pytest.importorskip("mcp")
    for name in (".cursor", ".gemini"):
        (Path.home() / name).mkdir(parents=True)
    monkeypatch.setattr(install, "find_executable", lambda: ("/usr/bin/titrate", ""))
    tools = {t["name"]: t for t in api.settings({})["tools"]}
    assert tools["Cursor"] == {"id": "Cursor", "name": "Cursor", "on": False, "can": True, "ours": False}
    api.connect({"tool": "Cursor"})
    assert {t["name"]: t["on"] for t in api.settings({})["tools"]}["Cursor"] is True
    assert not (Path.home() / ".gemini" / "settings.json").exists()
    assert [c["tool"] for c in config.load_manifest()["changes"]] == ["Cursor"]
    with pytest.raises(Refused, match="cannot be connected"):
        api.connect({"tool": "Notepad"})
    (Path.home() / ".gemini" / "settings.json").write_text("// mine\n{}", encoding="utf-8")
    with pytest.raises(Refused, match="yourself"):
        api.connect({"tool": "Gemini CLI"})
