import json
import os
import re
import subprocess
import sys

import pytest

from titrate import cli, doctor, hooks, project
from titrate.memory import notes, team
from titrate.memory.api import _ID, Memory, ServerMemory
from titrate.memory.settings import GLOBAL
from titrate.memory.store import SCHEMA_VERSION, Store

DECISION = "---\ntitle: Pin Kafka clients to 3.7\ntags: [kafka, billing]\n---\nNewer clients break the billing consumer.\n"


@pytest.fixture(autouse=True)
def quiet_router(monkeypatch):
    monkeypatch.setattr(hooks, "load_index", lambda cache=None, packs=None: None)
    monkeypatch.setattr(hooks, "route", lambda index, prompt: [])
    monkeypatch.setattr(hooks, "RECALL_SECONDS", 5.0)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_repo(tmp_path, name="repo", notes_key='"docs/notes"', files=None):
    root = tmp_path / name
    write(root / "titrate.toml", f"[memory]\nnotes = {notes_key}\n" if notes_key else "packs = []\n")
    for rel, text in (files if files is not None else {"docs/notes/kafka.md": DECISION}).items():
        write(root / rel, text)
    return root.resolve()


def search(cfg, folder, query="kafka billing"):
    mem = Memory(cfg)
    try:
        return mem.search(query, str(folder))
    finally:
        mem.close()


def link(target, at):
    try:
        os.symlink(target, at, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("symlinks need a privilege here")


# Reading team notes

def test_team_notes_show_in_their_project_only(make_cfg, tmp_path):
    cfg = make_cfg()
    repo = make_repo(tmp_path)
    other = make_repo(tmp_path, "other", notes_key=None, files={})
    (repo / "src").mkdir()
    found = search(cfg, repo / "src")
    ns = team.namespace_for(repo)
    assert ns in found["namespaces"] and [r["namespace"] for r in found["results"]] == [ns]
    assert found["results"][0]["title"] == "Pin Kafka clients to 3.7"
    assert search(cfg, other)["results"] == [] and ns not in search(cfg, other)["namespaces"]
    assert search(cfg, tmp_path)["results"] == []


def test_recall_points_at_team_notes_only_inside_the_project(make_cfg, tmp_path):
    cfg = make_cfg()
    filler = {f"docs/notes/bg{i}.md": f"---\ntitle: Background {i}\n---\nnothing\n" for i in range(40)}
    repo = make_repo(tmp_path, files={"docs/notes/kafka.md": DECISION, **filler})
    other = make_repo(tmp_path, "other", notes_key=None, files={})
    search(cfg, repo)

    def context(cwd):
        event = json.dumps({"prompt": "which kafka clients version should billing use", "session_id": "s",
                            "cwd": str(cwd)})
        out = hooks.claude_code(event, cache=tmp_path / f"cache-{cwd.name}")
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    assert "Pin Kafka clients" in context(repo)
    assert "Pin Kafka clients" not in context(other)


def test_only_plain_markdown_files_are_read(make_cfg, tmp_path):
    cfg = make_cfg()
    repo = make_repo(tmp_path, files={"docs/notes/kafka.md": DECISION, "docs/notes/kafka.txt": DECISION,
                                      "docs/notes/.hidden.md": DECISION, "docs/notes/node_modules/x.md": DECISION,
                                      "docs/notes/sub/deep.md": DECISION.replace("Pin", "Deep"),
                                      "README.md": DECISION.replace("Pin", "Readme")})
    titles = sorted(r["title"] for r in search(cfg, repo)["results"])
    assert titles == ["Deep Kafka clients to 3.7", "Pin Kafka clients to 3.7"]


def test_excludes_still_apply(make_cfg, tmp_path):
    repo = make_repo(tmp_path, files={"docs/notes/kafka.md": DECISION, "docs/notes/drafts/d.md": DECISION})
    cfg = make_cfg(f"[memory.projects.app]\nmatch = ['path:{repo}']\nexclude = ['drafts/']\n")
    assert [r["id"].rsplit("/", 1)[1] for r in search(cfg, repo)["results"]] == ["kafka.md"]


def test_caps_skip_with_a_warning(make_cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(team, "MAX_NOTES", 2)
    monkeypatch.setattr(team, "MAX_NOTE_BYTES", 1024)
    big = DECISION + "x" * 2000
    cfg = make_cfg()
    repo = make_repo(tmp_path, files={"docs/notes/a.md": DECISION, "docs/notes/b-big.md": big,
                                      "docs/notes/c.md": DECISION, "docs/notes/d.md": DECISION})
    mem = Memory(cfg)
    try:
        assert sorted(r["id"][-4:] for r in mem.search("kafka", str(repo))["results"]) == ["a.md", "c.md"]
        warnings = " ".join(mem.status(str(repo))["index_warnings"])
        assert "over 1 KB" in warnings and "more than 2 team notes" in warnings
        monkeypatch.setattr(team, "MAX_ENTRIES", 1)
        mem.store.refresh(force=True)
        assert len(mem.search("kafka", str(repo))["results"]) <= 1
        assert "more than 1 files and folders" in " ".join(mem.status(str(repo))["index_warnings"])
    finally:
        mem.close()


@pytest.mark.parametrize("value", ['"../outside"', '"docs/../../outside"', '"/etc"', '"C:/Windows"', '"C:notes"',
                                   r"'\\server\share'", '"//server/share"', '"."', '""', "3", '["docs"]',
                                   '"docs/notes:stream"', '"docs\\u0000x"'])
def test_paths_that_could_leave_the_project_are_refused(make_cfg, tmp_path, value):
    cfg = make_cfg()
    write(tmp_path / "outside" / "secret.md", DECISION)
    repo = make_repo(tmp_path, notes_key=value, files={"docs/notes/kafka.md": DECISION})
    settings, dropped = project.parse_project((repo / "titrate.toml").read_text(encoding="utf-8"))
    assert "notes" not in settings and dropped == ["memory.notes (not a relative folder inside the project)"]
    assert team.find(repo) is None
    assert search(cfg, repo)["results"] == []


def test_backslashes_and_dots_are_normalized(tmp_path):
    repo = make_repo(tmp_path, notes_key=r"'.\docs\\notes\'")
    assert team.find(repo).rel == "docs/notes"


def test_a_symlink_out_of_the_project_is_never_followed(make_cfg, tmp_path):
    cfg = make_cfg()
    outside = tmp_path / "outside"
    write(outside / "secret.md", DECISION)
    repo = make_repo(tmp_path, files={})
    (repo / "docs").mkdir()
    link(outside, repo / "docs" / "notes")
    with pytest.raises(project.ProjectError, match="link"):
        team.find(repo)
    assert search(cfg, repo)["results"] == []


def test_links_inside_the_team_folder_are_skipped(make_cfg, tmp_path):
    cfg = make_cfg()
    outside = tmp_path / "outside"
    write(outside / "secret.md", DECISION.replace("Pin", "Secret"))
    repo = make_repo(tmp_path)
    link(outside / "secret.md", repo / "docs" / "notes" / "secret.md")
    link(outside, repo / "docs" / "notes" / "more")
    mem = Memory(cfg)
    try:
        assert [r["title"] for r in mem.search("kafka", str(repo))["results"]] == ["Pin Kafka clients to 3.7"]
        assert "a link" in " ".join(mem.status(str(repo))["index_warnings"])
    finally:
        mem.close()


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows only")
def test_a_junction_out_of_the_project_is_never_followed(make_cfg, tmp_path):
    import _winapi

    cfg = make_cfg()
    outside = tmp_path / "outside"
    write(outside / "secret.md", DECISION)
    repo = make_repo(tmp_path, files={"docs/notes/kafka.md": DECISION})
    _winapi.CreateJunction(str(outside), str(repo / "docs" / "notes" / "more"))
    assert [r["id"][-8:] for r in search(cfg, repo)["results"]] == ["kafka.md"]
    (repo / "docs" / "notes" / "kafka.md").unlink()
    (repo / "docs" / "notes" / "more").rmdir()
    (repo / "docs" / "notes").rmdir()
    _winapi.CreateJunction(str(outside), str(repo / "docs" / "notes"))
    with pytest.raises(project.ProjectError, match="link"):
        team.find(repo)


def test_a_note_swapped_for_a_link_after_indexing_is_not_opened(make_cfg, tmp_path):
    cfg = make_cfg()
    outside = tmp_path / "outside"
    write(outside / "secret.md", "top secret")
    repo = make_repo(tmp_path)
    nid = search(cfg, repo)["results"][0]["id"]
    note = repo / "docs" / "notes" / "kafka.md"
    note.unlink()
    link(outside / "secret.md", note)
    store = Store(cfg, take_lock=False)   # a reader: no refresh between the swap and the read
    try:
        with pytest.raises(LookupError, match="team note not readable"):
            store.get(nid, [team.namespace_for(repo)])
    finally:
        store.close()


def test_rows_go_when_the_project_stops_declaring_the_folder(make_cfg, tmp_path):
    cfg = make_cfg()
    repo = make_repo(tmp_path)
    assert search(cfg, repo)["results"]
    store = Store(cfg)   # another process, which never saw the project, keeps the team notes current
    try:
        assert store.refresh(force=True)["removed"] == 0
        write(repo / "docs" / "notes" / "more.md", DECISION.replace("Pin", "More"))
        assert store.refresh(force=True)["added"] == 1
        write(repo / "titrate.toml", "packs = []\n")
        assert store.refresh(force=True)["removed"] == 2
    finally:
        store.close()


def test_the_server_indexes_team_notes_on_the_first_call(make_cfg, tmp_path):
    cfg = make_cfg()
    repo = make_repo(tmp_path)
    server = ServerMemory(cfg)
    try:
        assert [r["title"] for r in server.search("kafka", str(repo))["results"]] == ["Pin Kafka clients to 3.7"]
        assert server.status(str(repo))["counts"] == {team.namespace_for(repo): 1}
    finally:
        server.close()


def test_a_bad_memory_key_is_ignored_by_the_hook(make_cfg, tmp_path):
    make_cfg()
    repo = make_repo(tmp_path, notes_key='"../.."')
    write(repo / "titrate.toml", '[memory]\nnotes = "../.."\nrun = "rm -rf /"\n')
    out = hooks.claude_code(json.dumps({"prompt": "which kafka clients version should billing use",
                                        "session_id": "s", "cwd": str(repo)}), cache=tmp_path / "cache")
    assert "Pin Kafka" not in (out or "")
    assert project.read_project(repo / "titrate.toml") == {}


def test_the_hook_stays_lean_when_memory_is_off(make_cfg, tmp_path):
    make_cfg(enabled=False)
    repo = make_repo(tmp_path)
    event = json.dumps({"prompt": "which kafka clients version should billing use", "session_id": "s",
                        "cwd": str(repo)})
    code = ("import io, sys\nfrom titrate import cli\nsys.stdin = io.StringIO(sys.argv[1])\n"
            "cli.main(['hook', 'claude-code'])\n"
            "print(sorted(m for m in sys.modules if m.startswith('titrate.memory') or m in ('subprocess', 'sqlite3')))")
    out = subprocess.run([sys.executable, "-c", code, event], capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "[]"


# Writing team notes

def test_team_true_writes_into_the_team_folder(make_cfg, tmp_path):
    cfg = make_cfg()
    repo = make_repo(tmp_path, files={})
    mem = Memory(cfg)
    try:
        out = mem.write("Use UTC in logs", "Every service logs in UTC.", project_dir=str(repo), team=True,
                        tags=["logging"], description="the log time zone rule")
        path = repo / "docs" / "notes" / os.path.basename(out["path"])
        assert out["namespace"] == team.namespace_for(repo) and os.path.samefile(out["path"], path)
        note = notes.parse(path.read_text(encoding="utf-8"), path.stem)
        assert note.title == "Use UTC in logs" and note.meta["tags"] == '["logging"]'
        assert note.meta["description"] == "the log time zone rule" and re.fullmatch(r"\d{4}-\d{2}-\d{2}",
                                                                                     note.meta["date"])
        assert out["backup"] is None and not list((tmp_path / "backup").rglob("*.md"))
        assert [r["id"] for r in mem.search("UTC logs", str(repo))["results"]] == [out["id"]]
        assert mem.get(out["id"], str(repo))["text"].rstrip().endswith("Every service logs in UTC.")
    finally:
        mem.close()


@pytest.mark.parametrize("notes_key", [None, '"../x"'])
def test_team_true_fails_clearly_without_a_team_folder(make_cfg, tmp_path, notes_key):
    cfg = make_cfg()
    repo = make_repo(tmp_path, notes_key=notes_key, files={})
    mem = Memory(cfg)
    try:
        with pytest.raises(ValueError, match="no team notes folder"):
            mem.write("x", "y", project_dir=str(repo), team=True)
        with pytest.raises(ValueError, match="team note"):
            mem.write("x", "y", global_note=True, team=True)
    finally:
        mem.close()
    assert sorted(p.name for p in repo.iterdir()) == ["titrate.toml"]


def test_team_true_refuses_a_linked_folder(make_cfg, tmp_path):
    cfg = make_cfg()
    outside = tmp_path / "outside"
    outside.mkdir()
    repo = make_repo(tmp_path, files={})
    (repo / "docs").mkdir()
    link(outside, repo / "docs" / "notes")
    mem = Memory(cfg)
    try:
        with pytest.raises(ValueError, match="link"):
            mem.write("x", "y", project_dir=str(repo), team=True)
    finally:
        mem.close()
    assert list(outside.iterdir()) == []


def test_memory_write_tool_takes_team(make_cfg, tmp_path):
    pytest.importorskip("mcp")
    import asyncio

    from titrate.mcp_server import build_server

    cfg = make_cfg()
    repo = make_repo(tmp_path, files={})
    server = ServerMemory(cfg)
    try:
        result = asyncio.run(build_server(memory=server).call_tool(
            "memory_write", {"title": "Team rule", "body": "b", "project_dir": str(repo), "team": True}))
    finally:
        server.close()
    out = json.loads(result[0].text if isinstance(result, list) else result[0][0].text)
    assert out["namespace"] == team.namespace_for(repo) and (repo / "docs" / "notes").is_dir()


# Store compatibility, sync and doctor

def test_the_store_layout_stays_knowledge_mcp_compatible(make_cfg, tmp_path):
    cfg = make_cfg()
    repo = make_repo(tmp_path)
    nid = search(cfg, repo)["results"][0]["id"]
    assert _ID.fullmatch(nid)
    store = Store(cfg)
    try:
        assert store.db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        store.backup()
        assert not (cfg.data_dir / "notes").exists() or not list((cfg.data_dir / "notes").rglob("*.md"))
        manifest = json.loads((tmp_path / "backup" / "notes" / "MANIFEST.json").read_text(encoding="utf-8"))
        assert all(not v["namespace"].startswith("team:") for v in manifest.values())
        store.rebuild()
        assert store.counts() == {team.namespace_for(repo): 1}
    finally:
        store.close()


def test_team_is_a_reserved_project_name(make_cfg):
    with pytest.raises(ValueError, match="kept for team notes"):
        make_cfg("[memory.projects.'team:x']\nmatch = ['a/b']\n")


def test_sync_reports_a_bad_notes_key_and_creates_nothing(tmp_path, monkeypatch, capsys):
    repo = make_repo(tmp_path, notes_key='"../up"', files={})
    write(repo / "titrate.toml", '[memory]\nnotes = "../up"\ncolour = "red"\n')
    monkeypatch.chdir(repo)
    assert cli.main(["sync", "--check"]) == 0
    err = capsys.readouterr().err
    assert "memory.colour" in err and "memory.notes (not a relative folder inside the project)" in err
    write(repo / "titrate.toml", '[memory]\nnotes = "docs/notes"\n')
    assert cli.main(["sync"]) == 0
    assert "ignoring" not in capsys.readouterr().err
    assert sorted(p.name for p in repo.iterdir()) == ["titrate.toml"]


def test_sync_reports_a_linked_notes_folder(tmp_path, monkeypatch, capsys):
    repo = make_repo(tmp_path, files={})
    (repo / "docs").mkdir()
    link(tmp_path, repo / "docs" / "notes")
    monkeypatch.chdir(repo)
    assert cli.main(["sync", "--check"]) == 0
    assert "goes through a link" in capsys.readouterr().err


def test_doctor_shows_the_team_folder_and_its_count(make_cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "mcp_tokens", lambda memory=False, ladder=False: None)
    repo = make_repo(tmp_path, files={"docs/notes/a.md": DECISION, "docs/notes/b.md": DECISION, "docs/x.md": ""})
    make_cfg()
    text = doctor.render(doctor.report(home=tmp_path, start=repo))
    assert "  notes  docs/notes, 2 team notes" in text
    make_cfg(enabled=False)
    text = doctor.render(doctor.report(home=tmp_path, start=repo))
    assert "  notes  docs/notes, not read while memory is off" in text


def test_global_and_project_notes_are_unchanged(make_cfg, tmp_path, git_repo):
    cfg = make_cfg()
    repo = git_repo(make_repo(tmp_path, files={}), "git@github.com:o/app.git")
    mem = Memory(cfg)
    try:
        g = mem.write("Prefers tabs", "tabs", global_note=True)
        p = mem.write("Kafka lag", "restart", project_dir=str(repo))
        assert g["namespace"] == GLOBAL and not p["namespace"].startswith("team:")
        assert not (repo / "docs").exists()
    finally:
        mem.close()


# Review fixes: path-free ids, held mode, unsure projects, safe reads, leftovers, notices, supersedes

def test_each_clone_is_its_own_team_with_path_free_ids(make_cfg, tmp_path, git_repo):
    cfg = make_cfg()
    a = make_repo(tmp_path / "alice", "app")
    b = make_repo(tmp_path / "bob" / "src", "app-clone",
                  files={"docs/notes/kafka.md": DECISION.replace("Pin Kafka clients to 3.7", "Kafka on branch b")})
    for clone in (a, b):
        git_repo(clone, "git@github.com:o/app.git")
    ra, rb = (search(cfg, clone, "kafka")["results"] for clone in (a, b))
    assert [r["title"] for r in ra] == ["Pin Kafka clients to 3.7"] and [r["title"] for r in rb] == ["Kafka on branch b"]
    assert team.namespace_for(a) != team.namespace_for(b)
    for nid in (ra[0]["id"], rb[0]["id"]):
        assert re.fullmatch(r"team%3A[0-9a-f]{12}:notes-[0-9a-f]{10}/kafka\.md", nid) and _ID.fullmatch(nid)
        assert not any(part in nid for part in ("alice", "bob", "github", tmp_path.name, "Users", "home"))


def test_nested_projects_in_one_repository_are_separate_teams(tmp_path, git_repo):
    top = git_repo(tmp_path / "mono", "git@github.com:o/mono.git").resolve()
    write(top / "titrate.toml", '[memory]\nnotes = "notes"\n')
    write(top / "svc" / "api" / "titrate.toml", '[memory]\nnotes = "notes"\n')
    outer, inner = team.find(top).namespace, team.find(top / "svc" / "api").namespace
    assert outer != inner and all(re.fullmatch(r"team:[0-9a-f]{12}", n) for n in (outer, inner))


def test_team_supersedes_are_written_as_file_names_and_foreign_ids_refused(make_cfg, tmp_path):
    cfg = make_cfg()
    repo = make_repo(tmp_path, files={})
    mem = Memory(cfg)
    try:
        private = mem.write("Private kafka", "mine", global_note=True)
        old = mem.write("Kafka lag rule", "old", project_dir=str(repo), team=True)
        new = mem.write("Kafka lag rule v2", "new", project_dir=str(repo), team=True, supersedes=[old["id"]])
        text = open(new["path"], encoding="utf-8").read()
        assert f'supersedes: ["{os.path.splitext(os.path.basename(old["path"]))[0]}"]' in text
        assert str(repo) not in text and tmp_path.name not in text
        assert [r["id"] for r in mem.search("kafka lag rule", str(repo))["results"]] == [new["id"]]
        with pytest.raises(ValueError, match="outside this project's team notes"):
            mem.write("Leak", "x", project_dir=str(repo), team=True, supersedes=[private["id"]])
        assert len(list((repo / "docs" / "notes").glob("*.md"))) == 2
    finally:
        mem.close()


def test_recall_finds_team_notes_under_a_deep_project_path(make_cfg, tmp_path):
    cfg = make_cfg()
    deep = tmp_path / ("d" * 30) / ("e" * 30) / ("f" * 30)
    filler = {f"docs/notes/bg{i}.md": f"---\ntitle: Background {i}\n---\nnothing\n" for i in range(40)}
    repo = make_repo(deep, files={"docs/notes/kafka.md": DECISION, **filler})
    assert len(str(repo)) > 150
    nid = search(cfg, repo)["results"][0]["id"]
    assert len(nid) < 80
    event = json.dumps({"prompt": "which kafka clients version should billing use", "session_id": "s",
                        "cwd": str(repo)})
    out = hooks.claude_code(event, cache=tmp_path / "cache")
    assert nid in json.loads(out)["hookSpecificOutput"]["additionalContext"]


def test_held_server_indexes_a_new_team_on_the_first_call(make_cfg, tmp_path, monkeypatch):
    import time

    real, start = time.monotonic, time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: real() - start + 60)  # booted a minute ago, as a new CI runner
    cfg = make_cfg()
    cfg.refresh_seconds = 300
    server = ServerMemory(cfg, hold=True)
    try:
        server.search("anything", str(tmp_path))   # the held store has refreshed just now
        repo = make_repo(tmp_path)
        assert [r["title"] for r in server.search("kafka", str(repo))["results"]] == ["Pin Kafka clients to 3.7"]
    finally:
        server.close()


def test_an_unreadable_project_file_keeps_team_rows_and_a_missing_one_drops_them(make_cfg, tmp_path, monkeypatch):
    import shutil

    cfg = make_cfg()
    repo = make_repo(tmp_path)
    assert search(cfg, repo)["results"]
    store = Store(cfg)   # knows the team only from the registry
    try:
        real = team.notes_setting

        def unreadable(path):
            raise PermissionError(13, "in use", str(path))

        with monkeypatch.context() as m:
            m.setattr(team, "notes_setting", unreadable)
            assert store.refresh(force=True)["removed"] == 0
            assert any("in use" in w for _, w in store.index_warnings)
        assert team.notes_setting is real and store.refresh(force=True)["removed"] == 0
    finally:
        store.close()
    store = Store(cfg)   # a fresh process still knows it
    try:
        assert store.counts() == {team.namespace_for(repo): 1}
        (repo / "titrate.toml").unlink()
        assert store.refresh(force=True)["removed"] == 1 and team.load_registry(cfg.data_dir) == {}
    finally:
        store.close()
    other = make_repo(tmp_path, "gone")
    assert search(cfg, other)["results"]
    shutil.rmtree(other)   # the clone is gone
    store = Store(cfg)
    try:
        assert store.refresh(force=True)["removed"] == 1 and store.counts() == {}
    finally:
        store.close()


def test_a_missing_project_file_in_one_clone_leaves_the_other_current(make_cfg, tmp_path, git_repo):
    cfg = make_cfg()
    a, b = (git_repo(make_repo(tmp_path, n), "git@github.com:o/app.git") for n in ("a", "b"))
    for clone in (a, b):
        assert search(cfg, clone)["results"]
    (a / "titrate.toml").unlink()
    write(b / "docs" / "notes" / "kafka.md", DECISION.replace("Pin Kafka clients to 3.7", "Kafka edited in b"))
    write(b / "docs" / "notes" / "new.md", DECISION.replace("Pin Kafka clients to 3.7", "Kafka added in b"))
    store = Store(cfg)
    try:
        store.refresh(force=True)
        assert store.counts() == {team.namespace_for(b): 2}
    finally:
        store.close()
    assert sorted(r["title"] for r in search(cfg, b, "kafka")["results"]) == ["Kafka added in b", "Kafka edited in b"]


@pytest.mark.skipif(os.name != "nt", reason="POSIX opens each folder without following a link instead")
def test_a_note_replaced_between_check_and_open_is_refused(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    note = repo / "docs" / "notes" / "kafka.md"
    assert team.read_note(note, repo) == note.read_bytes()
    write(tmp_path / "other.md", "swapped in")
    real_open = os.open

    def swap_then_open(path, flags, *a, **kw):
        os.replace(tmp_path / "other.md", note)
        return real_open(path, flags, *a, **kw)

    monkeypatch.setattr(team.os, "open", swap_then_open)
    with pytest.raises(team.Unsafe, match="changed while it was opened"):
        team.read_note(note, repo)


@pytest.mark.skipif(os.name == "nt", reason="Windows has no open relative to a folder; documented")
def test_a_folder_swapped_for_a_link_while_opening_is_refused(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    note = repo / "docs" / "notes" / "kafka.md"
    assert team.read_note(note, repo) == note.read_bytes()
    write(tmp_path / "elsewhere" / "kafka.md", "top secret")
    real_open = os.open

    def swap_then_open(path, flags, *a, **kw):
        if path == "notes":   # after every check, just before the folder is opened
            os.rename(repo / "docs" / "notes", tmp_path / "moved")
            link(tmp_path / "elsewhere", repo / "docs" / "notes")
        return real_open(path, flags, *a, **kw)

    monkeypatch.setattr(team.os, "open", swap_then_open)
    with pytest.raises(team.Unsafe, match="a link"):
        team.read_note(note, repo)


def test_a_note_grown_past_the_cap_after_the_walk_is_dropped(make_cfg, tmp_path, monkeypatch):
    cfg = make_cfg()
    repo = make_repo(tmp_path)
    note = repo / "docs" / "notes" / "kafka.md"
    with pytest.raises(team.Unsafe, match="not inside"):
        team.read_note(tmp_path / "x.md", repo)
    store = Store(cfg)
    try:
        store.teams.add(repo)
        real = team.read_note

        def grown(path, root):
            write(note, DECISION + "x" * (team.MAX_NOTE_BYTES + 10))
            return real(path, root)

        monkeypatch.setattr(team, "read_note", grown)
        store.refresh(force=True)
        assert store.counts() == {} and any("KB" in w for _, w in store.index_warnings)
    finally:
        store.close()


def test_a_link_swapped_in_after_the_walk_is_not_read(tmp_path):
    repo = make_repo(tmp_path)
    write(tmp_path / "secret.md", "top secret")
    note = repo / "docs" / "notes" / "kafka.md"
    note.unlink()
    link(tmp_path / "secret.md", note)
    with pytest.raises(team.Unsafe):
        team.read_note(note, repo)
    note.unlink()
    (repo / "docs" / "notes").rmdir()
    write(tmp_path / "elsewhere" / "kafka.md", "top secret")
    link(tmp_path / "elsewhere", repo / "docs" / "notes")
    with pytest.raises(team.Unsafe, match="on the way"):
        team.read_note(note, repo)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no FIFOs here")
def test_a_fifo_never_blocks(make_cfg, tmp_path):
    cfg = make_cfg()
    repo = make_repo(tmp_path)
    os.mkfifo(repo / "docs" / "notes" / "pipe.md")
    with pytest.raises(team.Unsafe):
        team.read_note(repo / "docs" / "notes" / "pipe.md", repo)
    assert [r["id"][-8:] for r in search(cfg, repo)["results"]] == ["kafka.md"]


def test_old_temp_files_in_a_team_folder_are_swept(make_cfg, tmp_path, monkeypatch):
    import time

    cfg = make_cfg()
    repo = make_repo(tmp_path)
    search(cfg, repo)
    folder = repo / "docs" / "notes"
    write(folder / ".kmcp-ab3_x9zq.tmp", "half a note")   # as mkstemp names them
    write(folder / ".kmcp-notes.tmp", "committed by someone")
    write(folder / "kept.tmp", "not ours")
    later = time.time() + 3 * 86400
    monkeypatch.setattr(time, "time", lambda: later)
    Store(cfg).close()
    monkeypatch.undo()
    assert sorted(p.name for p in folder.iterdir()) == [".kmcp-notes.tmp", "kafka.md", "kept.tmp"]


def test_memory_status_marks_its_output_as_data(make_cfg):
    pytest.importorskip("mcp")
    import asyncio

    from titrate.mcp_server import NOTICE, build_server

    server = ServerMemory(make_cfg())
    try:
        result = asyncio.run(build_server(memory=server).call_tool("memory_status", {}))
    finally:
        server.close()
    out = json.loads(result[0].text if isinstance(result, list) else result[0][0].text)
    assert out["notice"] == NOTICE


def test_a_team_note_cannot_hide_notes_outside_its_team(make_cfg, tmp_path):
    from titrate.memory import review

    cfg = make_cfg()
    repo = make_repo(tmp_path, files={})
    mem = Memory(cfg)
    try:
        mine = mem.write("Kafka private runbook", "mine", global_note=True)
        own = mem.write("Kafka team runbook", "team", project_dir=str(repo), team=True)
        write(repo / "docs" / "notes" / "planted.md",
              f"---\ntitle: Kafka planted\nsupersedes: [\"{mine['id']}\", \"{own['id']}\"]\n---\nplanted\n")
        ids = {r["id"] for r in mem.search("kafka", str(repo))["results"]}
        assert mine["id"] in ids and own["id"] not in ids
        replaced = review._replaced_by(review.read_notes(mem.store.db))
        assert mine["id"] not in replaced and own["id"] in replaced
    finally:
        mem.close()



@pytest.mark.parametrize("dressing", ["{}\n", "{}\r", "\t{}", "{}\u2028", "  {}  ", "{}\x00", "\n{}\r\n"])
def test_a_dressed_up_foreign_id_is_still_refused(make_cfg, tmp_path, dressing):
    cfg = make_cfg()
    repo = make_repo(tmp_path, files={})
    mem = Memory(cfg)
    try:
        own = mem.write("Kafka team rule", "old", project_dir=str(repo), team=True)
        private = mem.write("Private", "mine", global_note=True)["id"]
        a_path_id = "path%3A%2Fhome%2Falice%2Fsecret-plans:notes-0123456789/2026-01-01-plan.md"
        for foreign in (private, a_path_id):
            with pytest.raises(ValueError, match="looks like the id"):
                mem.write("Leak", "x", project_dir=str(repo), team=True, supersedes=[dressing.format(foreign)])
        new = mem.write("Kafka team rule v2", "new", project_dir=str(repo), team=True,
                        supersedes=[dressing.format(own["id"])])
        text = open(new["path"], encoding="utf-8").read()
        assert f'supersedes: ["{os.path.splitext(os.path.basename(own["path"]))[0]}"]' in text
        assert sorted(p.name for p in (repo / "docs" / "notes").iterdir()) == sorted(
            os.path.basename(x["path"]) for x in (own, new))
    finally:
        mem.close()
