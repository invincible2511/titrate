import json
import os
import subprocess
import sys

import pytest
from second_brain import team
from second_brain.api import Memory, ServerMemory

from titrate import cli, doctor, hooks, project

DECISION = "---\ntitle: Pin Kafka clients to 3.7\ntags: [kafka, billing]\n---\nNewer clients break the billing consumer.\n"


@pytest.fixture(autouse=True)
def quiet_router(monkeypatch):
    monkeypatch.setattr(hooks, "load_index", lambda cache=None, packs=None: None)
    monkeypatch.setattr(hooks, "suggest", lambda index, prompt: ([], False))
    monkeypatch.setattr(hooks, "RECALL_SECONDS", 30.0)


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
            "print(sorted(m for m in sys.modules if m in ('second_brain.store', 'second_brain.recall', 'subprocess', 'sqlite3')))")
    out = subprocess.run([sys.executable, "-c", code, event], capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "[]"


# Writing team notes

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
    monkeypatch.setattr(doctor, "mcp_tokens", lambda **_: None)
    repo = make_repo(tmp_path, files={"docs/notes/a.md": DECISION, "docs/notes/b.md": DECISION, "docs/x.md": ""})
    make_cfg()
    text = doctor.render(doctor.report(home=tmp_path, start=repo))
    assert "  notes  docs/notes, 2 team notes" in text
    make_cfg(enabled=False)
    text = doctor.render(doctor.report(home=tmp_path, start=repo))
    assert "  notes  docs/notes, not read while memory is off" in text


# Review fixes: path-free ids, held mode, unsure projects, safe reads, leftovers, notices, supersedes
