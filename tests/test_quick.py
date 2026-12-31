"""The short way of the message hook: it says exactly what the full way says, or leaves the message to it."""

import json
import os
import subprocess
import sys

import pytest
from second_brain.config import config_dir
from second_brain.files import cache_dir

from titrate import config, hooks, quick
from titrate.skills import mine_dir

PROMPTS = ["write a job description for a warehouse manager with must-have skills", "make this SQL query faster",
           "thanks, looks good", "what time is it", "", "<task-notification>done</task-notification>"]


def message(prompt, session="", **more) -> str:
    return json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": prompt, **more})


@pytest.fixture
def ready(tmp_path, monkeypatch):
    """After the full way answered one message."""
    monkeypatch.chdir(tmp_path)
    assert quick_or_none(message("x y z")) is None
    hooks.claude_code(message("x y z"))
    assert quick_or_none(message("x y z")) == ""


def quick_or_none(text: str) -> str | None:
    try:
        return quick.answer(text)
    except (OSError, ValueError):   # run() then takes the full way, as for None
        return None


def test_the_folders_are_the_ones_everything_else_uses(monkeypatch):
    assert quick.places() == (str(config_dir()), str(cache_dir()))
    for var in ("APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(var, raising=False)
    assert quick.places() == (str(config_dir()), str(cache_dir()))


def test_both_ways_say_the_same(ready):
    said = [hooks.claude_code(message(p)) for p in PROMPTS]
    assert [quick.answer(message(p)) for p in PROMPTS] == said
    assert "writing-job-descriptions" in said[0] and "Possible skills" in said[1] and not any(said[2:])


def test_both_ways_remember_what_was_shown(ready):
    assert quick.answer(message(PROMPTS[0], "one")) and hooks.claude_code(message(PROMPTS[0], "two"))
    assert hooks.claude_code(message(PROMPTS[0], "one")) == quick.answer(message(PROMPTS[0], "two")) == ""


def test_a_changed_setting_takes_the_full_way_once(ready):
    config.save_settings({"packs": ["teacher"]})
    assert quick_or_none(message(PROMPTS[0])) is None
    assert hooks.claude_code(message(PROMPTS[0])) == quick.answer(message(PROMPTS[0])) == ""   # not in that pack


def test_a_changed_skill_takes_the_full_way(ready):
    own = mine_dir() / "skills" / "watering-plants"
    own.mkdir(parents=True)
    (own / "SKILL.md").write_text("---\nname: watering-plants\ndescription: Plans when to water house plants.\n---\nx\n", encoding="utf-8")
    assert quick_or_none(message("plan when to water my house plants")) is None
    assert "watering-plants" in hooks.claude_code(message("plan when to water my house plants"))
    assert "watering-plants" in quick.answer(message("plan when to water my house plants"))


def test_a_project_file_takes_the_full_way(ready, tmp_path):
    inner = tmp_path / "project" / "src"
    inner.mkdir(parents=True)
    assert quick.answer(message(PROMPTS[0], cwd=str(inner)))
    (tmp_path / "project" / "titrate.toml").write_text('packs = ["teacher"]\n', encoding="utf-8")
    assert quick.answer(message(PROMPTS[0], cwd=str(inner))) is None


@pytest.mark.parametrize(("memory", "short"), [({"enabled": True}, False), ({"enabled": True, "recall": False}, True),
                                               ({"enabled": False}, True)])
def test_recall_takes_the_full_way(ready, memory, short):
    config.save_settings({"memory": memory})
    hooks.claude_code(message("x y z"))
    assert (quick_or_none(message("x y z")) is not None) is short


def test_settings_that_cannot_be_read_take_the_full_way(ready):
    (config_dir()).mkdir(parents=True, exist_ok=True)
    (config_dir() / "titrate.toml").write_text("[memory\n", encoding="utf-8")
    hooks.claude_code(message("x y z"))
    assert quick_or_none(message("x y z")) is None


def test_the_note_holds_no_settings(ready):
    config.save_settings({"packs": ["teacher"], "ladder": {"key": "secret-value"}})
    hooks.claude_code(message("x y z"))
    note = cache_dir() / quick.NOTE
    assert "secret-value" not in note.read_text(encoding="utf-8")
    assert os.name == "nt" or note.stat().st_mode & 0o077 == 0


def test_the_short_way_loads_next_to_nothing(ready):
    code = ("import json, sys; before = set(sys.modules); sys.argv = ['titrate', 'hook', 'claude-code'];"
            "from titrate.__main__ import main; code = main();"
            "slow = ('pathlib', 'tomllib', 'hashlib', '_hashlib', 'typing', 'titrate.hooks', 'titrate.router', 'second_brain.files');"
            "print([m for m in slow if m in set(sys.modules) - before], code)")
    done = subprocess.run([sys.executable, "-c", code], input=message(PROMPTS[0], "s"), capture_output=True, text=True, encoding="utf-8")
    answer, loaded = done.stdout.strip().splitlines()
    assert "writing-job-descriptions" in answer
    assert loaded == ("[] 0" if sys.version_info >= (3, 12) else "['hashlib', '_hashlib'] 0"), done.stderr


def test_a_file_in_use_is_written_a_moment_later(tmp_path, monkeypatch):
    replace, tries = os.replace, []

    def busy(src, dst):
        tries.append(dst)
        if len(tries) < 3:
            raise PermissionError(13, "in use")
        replace(src, dst)

    monkeypatch.setattr(quick.os, "replace", busy)
    monkeypatch.setattr(quick.time, "sleep", lambda s: None)
    monkeypatch.setattr(quick.os, "name", "nt")
    quick.write_private(str(tmp_path / "seen.json"), "{}")
    assert (tmp_path / "seen.json").read_text() == "{}" and len(tries) == 3


def test_one_old_file_that_cannot_go_does_not_keep_the_others(tmp_path, monkeypatch):
    for name in ("seen-1.json", "seen-2.json", "seen-3.json"):
        (tmp_path / name).write_text("{}")
    os.utime(tmp_path / "seen-1.json", (1, 1))
    os.utime(tmp_path / "seen-2.json", (1, 1))
    unlink = os.unlink

    def gone_first(path):
        if str(path).endswith("seen-1.json"):
            raise FileNotFoundError(path)
        unlink(path)

    monkeypatch.setattr(quick.os, "unlink", gone_first)
    quick._forget_old(str(tmp_path))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["seen-1.json", "seen-3.json"]


@pytest.mark.parametrize("opening", [
    "<task-notification>\n<summary>Done</summary>", '<agent-message from="a1">', '<cross-session-message from="x">',
    '<system-reminder id="1">\nA report came in.',
    "[SYSTEM NOTIFICATION - NOT USER INPUT]", "Another Claude session sent a message:\n<agent-message>", "\n  <task-notification>"])
def test_a_message_no_person_wrote_gets_no_hint(ready, opening):
    text = message(f"{opening}\n{PROMPTS[0]}")
    assert hooks.claude_code(text) == quick.answer(text) == ""


def test_a_person_who_writes_about_such_a_message_still_gets_one(ready):
    text = message(PROMPTS[0] + ". Ignore the <task-notification> above.")
    assert "writing-job-descriptions" in quick.answer(text) and "writing-job-descriptions" in hooks.claude_code(text)


@pytest.mark.parametrize("event, handler", [([], "titrate.quick.run"), (["coord"], "titrate.hooks.run")])
def test_a_hook_that_takes_too_long_ends_quietly(event, handler):
    code = ("import sys, time, titrate.__main__ as m, titrate.quick, titrate.hooks\n"
            f"m.STEP_ASIDE = 0.2; {handler} = lambda *a: time.sleep(60)\n"
            f"sys.argv = ['titrate', 'hook', 'claude-code', *{event}]; sys.exit(m.main())")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=50)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_a_hook_that_makes_the_index_finishes_it(tmp_path):
    code = ("import sys, time, titrate.__main__ as m, titrate.quick as q, titrate.match as match\n"
            "def work():\n"
            "    match.building = True; time.sleep(1.5); print('made', flush=True); match.building = False; time.sleep(60)\n"
            "m.STEP_ASIDE = 0.2; q.run = work; sys.argv = ['titrate', 'hook', 'claude-code']; m.main()")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=50)
    assert (done.returncode, done.stdout.strip(), done.stderr) == (0, "made", "")


def test_the_gate_may_wait_longer(monkeypatch):
    from titrate import __main__

    monkeypatch.setattr(__main__, "_end_in_time", lambda seconds: pytest.fail("the gate waits for room"))
    monkeypatch.setattr("titrate.hooks.run", lambda event: 7)
    for event in ("gate", "guard", "precompact"):
        monkeypatch.setattr(sys, "argv", ["titrate", "hook", "claude-code", event])
        assert __main__.main() == 7
