import json
import subprocess
import sys

import pytest
from second_brain.settings import GLOBAL
from second_brain.store import Store

from titrate import config, doctor, hooks
from titrate.router import Hit

NOTES = [
    ("Pin Kafka clients to 3.7", "Newer clients break the billing consumer.", ["kafka", "billing"]),
    ("Postgres vacuum runbook", "Autovacuum stalls on the events table; run VACUUM ANALYZE by hand.", ["postgres"]),
    ("Release checklist", "Tag, build the wheel, publish, then update the plugin pin.", ["release"]),
    ("Why we chose OpenSearch over Elasticsearch", "Licence and the managed offering.", ["search", "decision"]),
    ("Windows path quirks", "Long paths need the registry switch; git needs core.longpaths.", ["windows", "git"]),
]


@pytest.fixture(autouse=True)
def quiet_router(monkeypatch):
    """No skills unless a test asks, and a generous budget so a slow machine cannot drop pointers by chance."""
    monkeypatch.setattr(hooks, "load_index", lambda cache=None, packs=None: None)
    monkeypatch.setattr(hooks, "suggest", lambda index, prompt: ([], False))
    monkeypatch.setattr(hooks, "RECALL_SECONDS", 30.0)


@pytest.fixture
def cfg(make_cfg):
    c = make_cfg()
    s = Store(c)
    try:
        for title, body, tags in NOTES:
            s.write(GLOBAL, title, body, {"tags": tags})
    finally:
        s.close()
    return c


def git(*args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "-c", "protocol.file.allow=always",
                    *args], check=True, capture_output=True)


def context(prompt, cwd, cache, session="s"):
    out = hooks.claude_code(json.dumps({"prompt": prompt, "session_id": session, "cwd": str(cwd)}), cache=cache)
    return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""


def pointers(text):
    return [line for line in text.splitlines() if line.startswith("[memory] ") and line != hooks.MEMORY_NOTICE]


# What it adds

def test_a_relevant_prompt_gets_a_pointer_and_the_notice(cfg, tmp_path):
    text = context("which kafka clients version should the billing consumer use", tmp_path, tmp_path / "c")
    lines = text.splitlines()
    assert lines[0] == hooks.MEMORY_NOTICE and lines.count(hooks.MEMORY_NOTICE) == 1
    [line] = pointers(text)
    assert line.startswith("[memory] global:") and ": Pin Kafka clients to 3.7 (" in line
    assert line.endswith(")") and "memory_get" in lines[0]
    assert "break the billing" not in text   # a pointer, never the note's text


# Settings and switches

def test_doctor_shows_recall_and_its_cost(cfg, make_cfg, monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "mcp_tokens", lambda **_: None)
    data = doctor.report(home=tmp_path)
    assert doctor.render_memory(data["memory"]).endswith(", recall on")
    per_note = data["token_costs"]["memory recall (per note)"]
    assert per_note == doctor.tokens(hooks.memory_line(*doctor.MEMORY_SAMPLE)) and 30 <= per_note <= 60
    assert data["token_costs"]["memory recall (notice)"] == doctor.tokens(hooks.MEMORY_NOTICE)
    make_cfg("recall = false\n")
    data = doctor.report(home=tmp_path)
    assert "recall off" in doctor.render_memory(data["memory"])
    assert "memory recall (per note)" not in data["token_costs"]


# Read only, quick, and never in the way

def test_the_hook_loads_neither_the_store_nor_the_writer_code(cfg, tmp_path):
    event = json.dumps({"prompt": "which kafka clients version should billing use", "session_id": "s",
                        "cwd": str(tmp_path)})
    code = ("import io, sys\nfrom titrate import cli, hooks\nhooks.RECALL_SECONDS = 30\nsys.stdin = io.StringIO(sys.argv[1])\n"
            "cli.main(['hook', 'claude-code'])\n"
            "print(sorted(m for m in sys.modules if m.startswith('second_brain') or m == 'subprocess'))")
    out = subprocess.run([sys.executable, "-c", code, event], capture_output=True, text=True, check=True).stdout
    *printed, modules = out.strip().splitlines()
    assert "Pin Kafka clients" in printed[0]
    assert "'second_brain.recall'" in modules
    assert "store" not in modules and "api" not in modules and "subprocess" not in modules


@pytest.mark.parametrize("extra", ["recall = 'yes'\n", "min_free_gb = 'x'\n", "[memory.projects.x]\nmatch = 'nope'\n"])
def test_fails_open_on_bad_settings_and_keeps_skill_hints(cfg, tmp_path, monkeypatch, extra):
    path = config.settings_path()
    path.write_text(path.read_text(encoding="utf-8") + extra.replace("'", '"'), encoding="utf-8")
    monkeypatch.setattr(hooks, "suggest", lambda index, prompt: ([Hit("some-skill", 1.0, "Does a thing.", "/s/SKILL.md")], True))
    text = context("which kafka clients version should billing use", tmp_path, tmp_path / "c")
    assert text == "[skills] some-skill: Does a thing. Read /s/SKILL.md if it applies."


# Skills and notes together

def test_skill_and_note_pointers_combine(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(hooks, "suggest", lambda index, prompt: ([Hit("some-skill", 1.0, "Does a thing.", "/s/SKILL.md")], True))
    prompt, cache = "which kafka clients version should billing use", tmp_path / "c"
    lines = context(prompt, tmp_path, cache).splitlines()
    assert lines[0].startswith("[skills] some-skill") and lines[1] == hooks.MEMORY_NOTICE
    assert len(lines) == 3 and ": Pin Kafka clients to 3.7 (" in lines[2]
    assert context(prompt, tmp_path, cache) == ""   # both already suggested in this session


def test_a_seen_skill_does_not_hide_a_fresh_note(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(hooks, "suggest", lambda index, prompt: ([Hit("some-skill", 1.0, "Does a thing.", "/s/SKILL.md")], True))
    cache = tmp_path / "c"
    assert context("tell me about some skill please", tmp_path, cache).startswith("[skills] some-skill")
    lines = context("which kafka clients version should billing use", tmp_path, cache).splitlines()
    assert lines[0] == hooks.MEMORY_NOTICE and len(lines) == 2


def test_without_a_session_id_notes_keep_coming(cfg, tmp_path):
    event = json.dumps({"prompt": "which kafka clients version should billing use", "cwd": str(tmp_path)})
    for _ in range(2):
        assert "Pin Kafka" in hooks.claude_code(event, cache=tmp_path / "c")
