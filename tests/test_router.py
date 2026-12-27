import json
import os
import threading
from pathlib import Path

import pytest

from titrate import hooks, router

SKILLS = {
    "teacher": {
        "creating-assessment-rubrics": "Builds an analytic rubric from a task and its learning objectives.",
        "writing-quiz-questions": "Writes quiz questions at mixed difficulty with an answer key.",
    },
    "developer": {
        "postgres-tuning": "Speeds up slow PostgreSQL queries using EXPLAIN plans and indexes.",
        "writing-code-reviews": "Writes a code review for a pull request with clear, kind comments.",
    },
}


# Scores are tuned for collections of about a hundred skills; with only a handful, term rarity (IDF) is too flat
# for anything to pass the minimum score, so the fixture pads the index with unrelated skills.
FILLER_WORDS = ["garden", "invoice", "travel", "recipe", "budget", "poetry", "fitness", "weather", "music", "legal"]
SKILLS["filler"] = {
    f"{a}-{b}-helper": f"Helps with {a} and {b} tasks for everyday {a} planning."
    for i, a in enumerate(FILLER_WORDS)
    for b in FILLER_WORDS[i + 1:i + 5]
}


# Example requests feed the index the way the library's trigger cases do.
EXAMPLES = {
    "creating-assessment-rubrics": [
        "make a marking scheme for my essay task", "rubric for a year 9 essay with clear levels",
        "how should I grade this history essay task fairly", "build a rubric for my students' essay task",
    ],
    "writing-quiz-questions": [
        "write ten quiz questions on fractions", "make a quick quiz with an answer key for my class",
    ],
    "postgres-tuning": [
        "my postgresql query is slow", "speed up this slow query on postgres",
        "why is my postgresql query so slow, the explain plan shows a seq scan", "postgres query slow, need an index",
    ],
    "writing-code-reviews": ["review my pull request and leave kind comments", "write review comments for this PR"],
}


@pytest.fixture
def root(tmp_path):
    base = tmp_path / "content"
    (base / "skills").mkdir(parents=True)
    (base / "skills" / "roles.yml").write_text("".join(f"- id: {r}\n" for r in SKILLS), encoding="utf-8")
    for role, entries in SKILLS.items():
        for name, desc in entries.items():
            folder = base / "skills" / role / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n# T\n", encoding="utf-8")
    triggers = base / "evals" / "triggers"
    triggers.mkdir(parents=True)
    for name, requests in EXAMPLES.items():
        data = {"skill": name, "should_trigger": requests, "should_not_trigger": []}
        (triggers / f"{name}.yml").write_text(json.dumps(data), encoding="utf-8")
    return base


@pytest.fixture(autouse=True)
def fixture_scale_thresholds(monkeypatch):
    # The tuned thresholds fit the real library of about a hundred skills (guarded in test_accuracy.py); a small
    # fixture scores lower, so these tests check the routing logic with thresholds scaled to it.
    monkeypatch.setattr(router, "MIN_SCORE", 4.0)
    monkeypatch.setattr(router, "MIN_TERMS", 3)


@pytest.fixture
def index(root, tmp_path):
    return router.load_index(root, cache=tmp_path / "cache")


def names(hits):
    return [h.name for h in hits]


def test_stem_maps_forms_to_one_key():
    assert router.stem("queries") == router.stem("query")
    assert router.stem("running") == "run"
    assert router.stem("rubrics") == router.stem("rubric")
    assert router.stem("class") == "class"


def test_words_drop_stopwords_digits_and_single_letters():
    assert router.words("Please make me a quiz for 9 kids") == ["quiz", "kid"]


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("write a rubric for my essay task", ["creating-assessment-rubrics"]),
        ("my postgresql query is slow, can you help", ["postgres-tuning"]),
        ("use writing quiz questions for my class", ["writing-quiz-questions"]),
    ],
)
def test_routes_to_the_skill_the_request_is_about(index, prompt, expected):
    assert names(router.route(index, prompt)) == expected


@pytest.mark.parametrize("prompt", ["what is the capital of France", "write something", "review this", ""])
def test_generic_or_unrelated_requests_load_nothing(index, prompt):
    assert router.route(index, prompt) == []


def test_candidates_rank_without_thresholds(index):
    found = router.candidates(index, "quiz", limit=3)
    assert found and found[0].name == "writing-quiz-questions"
    assert router.route(index, "quiz") == []


def test_never_more_than_two_hits(index):
    prompt = "rubric quiz postgresql code review all at once"
    assert len(router.route(index, prompt)) <= router.MAX_HITS


def test_pasted_material_is_ignored_when_the_user_wrote_enough(index):
    pasted = "<pasted_content id=1>slow postgresql query explain plan index</pasted_content>"
    assert router.route(index, f"please write a rubric for this essay task {pasted}")[0].name == (
        "creating-assessment-rubrics"
    )


def test_plain_path_strips_extended_prefix_only():
    prefix = chr(92) * 2 + "?" + chr(92)
    assert router.plain_path(prefix + os.path.join("C:", "x", "SKILL.md")) == os.path.join("C:", "x", "SKILL.md")
    assert router.plain_path("/opt/SKILL.md") == "/opt/SKILL.md"


def test_display_path_shortens_home_only_on_a_folder_boundary(monkeypatch, tmp_path):
    home = tmp_path / "al"
    monkeypatch.setattr(router.Path, "home", lambda: home)
    assert router.display_path(home / "x" / "SKILL.md") == "~" + os.sep + os.path.join("x", "SKILL.md")
    sibling = tmp_path / "alice" / "SKILL.md"
    assert router.display_path(sibling) == str(sibling)


def test_display_path_never_shortens_with_a_root_home(monkeypatch):
    monkeypatch.setattr(router.Path, "home", lambda: Path(os.sep))
    assert router.display_path(os.path.join(os.sep, "opt", "SKILL.md")) == os.path.join(os.sep, "opt", "SKILL.md")


def test_index_holds_absolute_paths_for_tools(index):
    paths = [d["path"] for d in index["docs"]]
    assert all(Path(p).is_absolute() and not p.startswith("~") for p in paths)


def test_index_is_cached_and_rebuilt_only_when_a_skill_changes(root, tmp_path, monkeypatch):
    calls = []
    real_build = router.build_index
    monkeypatch.setattr(router, "build_index", lambda *args: calls.append(1) or real_build(*args))
    cache = tmp_path / "cache"
    router.load_index(root, cache=cache)
    router.load_index(root, cache=cache)
    assert len(calls) == 1
    skill_md = root / "skills" / "teacher" / "writing-quiz-questions" / "SKILL.md"
    skill_md.write_text(skill_md.read_text(encoding="utf-8") + "\nMore.\n", encoding="utf-8")
    router.load_index(root, cache=cache)
    assert len(calls) == 2


def test_same_size_edit_with_old_timestamp_rebuilds(root, tmp_path, monkeypatch):
    # Wheels install with fixed timestamps, so the cache key must change with content, not times.
    cache = tmp_path / "cache"
    skill_md = root / "skills" / "teacher" / "writing-quiz-questions" / "SKILL.md"
    stamp = skill_md.stat().st_mtime_ns
    router.load_index(root, cache=cache)
    text = skill_md.read_text(encoding="utf-8")
    skill_md.write_text(text.replace("quiz", "QUIZ"), encoding="utf-8")
    os.utime(skill_md, ns=(stamp, stamp))
    calls = []
    real_build = router.build_index
    monkeypatch.setattr(router, "build_index", lambda *args: calls.append(1) or real_build(*args))
    router.load_index(root, cache=cache)
    assert calls == [1]


def test_rebuild_removes_the_old_index(root, tmp_path):
    cache = tmp_path / "cache"
    router.load_index(root, cache=cache)
    skill_md = root / "skills" / "teacher" / "writing-quiz-questions" / "SKILL.md"
    skill_md.write_text(skill_md.read_text(encoding="utf-8") + " More.", encoding="utf-8")
    router.load_index(root, cache=cache)
    assert len(list(cache.glob("router-*.json"))) == 1


def test_each_pack_set_keeps_its_own_index(root, tmp_path, monkeypatch):
    # Projects with different packs share one cache; switching between them must not rebuild every time.
    calls = []
    real_build = router.build_index
    monkeypatch.setattr(router, "build_index", lambda *args: calls.append(1) or real_build(*args))
    cache = tmp_path / "cache"
    teacher = router.load_index(root, cache=cache, packs=["teacher"])
    developer = router.load_index(root, cache=cache, packs=["developer"])
    assert router.load_index(root, cache=cache, packs=["teacher"]) == teacher
    assert router.load_index(root, cache=cache, packs=["developer"]) == developer
    assert len(calls) == 2
    assert {d["name"] for d in teacher["docs"]} == set(SKILLS["teacher"])


def test_unwritable_cache_still_routes(root, tmp_path):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")
    index = router.load_index(root, cache=blocker / "cache")
    assert names(router.route(index, "write a rubric for my essay task")) == ["creating-assessment-rubrics"]


def run_hook(root, cache, monkeypatch, payload):
    monkeypatch.setattr(hooks, "load_index", lambda cache=None, packs=None: router.load_index(root, cache=cache))
    return hooks.claude_code(payload if isinstance(payload, str) else json.dumps(payload), cache=cache)


def test_hook_points_to_skill_once_per_session(root, tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    event = {"prompt": "write a rubric for my essay task", "session_id": "abc"}
    first = json.loads(run_hook(root, cache, monkeypatch, event))
    context = first["hookSpecificOutput"]["additionalContext"]
    assert first["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert context.startswith("[skills] creating-assessment-rubrics: Builds an analytic rubric")
    assert "SKILL.md if it applies." in context
    assert run_hook(root, cache, monkeypatch, event) == ""
    assert run_hook(root, cache, monkeypatch, {**event, "session_id": "other"}) != ""


def test_hook_without_session_id_does_not_silence_later_hints(root, tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    event = {"prompt": "write a rubric for my essay task"}
    assert run_hook(root, cache, monkeypatch, event) != ""
    assert run_hook(root, cache, monkeypatch, event) != ""


def test_hook_still_hints_when_the_cache_cannot_be_written(root, tmp_path, monkeypatch):
    index = router.load_index(root, cache=tmp_path / "good")
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(hooks, "load_index", lambda cache=None, packs=None: index)
    out = hooks.claude_code(json.dumps({"prompt": "write a rubric for my essay task", "session_id": "s"}),
                            cache=blocker / "cache")
    assert "creating-assessment-rubrics" in out


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        {"prompt": "", "session_id": "s"},
        {"prompt": "<task-notification> write a rubric for my essay task", "session_id": "s"},
        {"prompt": "what is the capital of France", "session_id": "s"},
    ],
)
def test_hook_stays_silent_when_nothing_applies(root, tmp_path, monkeypatch, payload):
    assert run_hook(root, tmp_path / "cache", monkeypatch, payload) == ""


def test_hook_fails_open(monkeypatch, tmp_path):
    def boom(cache=None, packs=None):
        raise RuntimeError("broken index")

    monkeypatch.setattr(hooks, "load_index", boom)
    assert hooks.claude_code(json.dumps({"prompt": "anything", "session_id": "s"}), cache=tmp_path) == ""


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to replace a file that is being read")
def test_write_atomic_waits_for_a_reader(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text("old", encoding="utf-8")
    reader = path.open(encoding="utf-8")
    threading.Timer(0.1, reader.close).start()
    router.write_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "new" and list(tmp_path.iterdir()) == [path]


def test_write_atomic_keeps_line_endings_and_creates_private_files_private(tmp_path):
    path = tmp_path / "seen.json"
    router.write_atomic(path, "a\nb\r\n", newline="", private=True)
    assert path.read_bytes() == b"a\nb\r\n"
    router.write_atomic(path, "a\n")
    assert path.read_bytes() == b"a" + os.linesep.encode()
    if os.name == "nt":
        return
    old = os.umask(0o022)
    try:
        assert path.stat().st_mode & 0o777 == 0o600   # a later write keeps the mode
        path.unlink()
        router.write_atomic(path, "{}")
        assert path.stat().st_mode & 0o777 == 0o644
        router.write_atomic(path, "{}", private=True)
        assert path.stat().st_mode & 0o777 == 0o644   # an existing file's mode is the user's to change
    finally:
        os.umask(old)
