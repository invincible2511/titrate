"""The terse A/B runner: reading model replies and the per-skill decision rule (D9)."""

import json
import sys
from pathlib import Path

import pytest

from titrate.skills import SkillInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import ab_terse  # noqa: E402


def test_reply_json_is_found_inside_other_text():
    reply = 'Thinking...\n{"1": "alpha", "2": "None", "3": "`beta`"}\nDone.'
    assert ab_terse.parse(reply, 3) == {1: "alpha", 2: "none", 3: "beta"}


def test_a_reply_missing_most_answers_is_rejected():
    assert ab_terse.parse('{"1": "alpha"}', 5) is None
    assert ab_terse.parse("no json here", 2) is None


SKILLS = [SkillInfo("alpha", "A long plain description of the alpha skill and when to use it.", "general", None),
          SkillInfo("beta", "A long plain description of the beta skill and when to use it.", "general", None)]
TERSE = {"alpha": {"terse": "Alpha."}, "beta": {"terse": "Beta."}}
ITEMS = [{"prompt": "a1", "expect": "alpha"}, {"prompt": "a2", "expect": "alpha"}, {"prompt": "a3", "expect": "alpha"},
         {"prompt": "b1", "expect": "beta"}, {"prompt": "b2", "expect": "beta"}, {"prompt": "n1", "avoid": "beta"}]
RIGHT = ["alpha", "alpha", "alpha", "beta", "beta", "none"]


def uses(result: dict) -> dict:
    return {r["skill"]: r["use"] for r in result["per_skill"]}


@pytest.mark.parametrize(
    ("terse", "alpha", "beta"),
    [
        # terse finds alpha just as often and beta's near miss stays clean: both terse
        (RIGHT, "terse", "terse"),
        # terse loses an alpha hit: alpha stays plain
        (["alpha", "none", "alpha", "beta", "beta", "none"], "plain", "terse"),
        # terse loads beta on its near miss: beta stays plain
        (RIGHT[:5] + ["beta"], "terse", "plain"),
    ],
)
def test_terse_wins_only_with_fewer_tokens_no_fewer_hits_and_no_more_wrong_picks(terse, alpha, beta):
    assert uses(ab_terse.score(ITEMS, {"plain": RIGHT, "terse": terse}, SKILLS, TERSE)) == {"alpha": alpha, "beta": beta}


def test_only_requests_both_variants_answered_are_compared():
    result = ab_terse.score(ITEMS, {"plain": RIGHT, "terse": ["alpha", "?", "alpha", "beta", "beta", "none"]}, SKILLS, TERSE)
    assert result["compared"] == 5
    assert uses(result)["alpha"] == "terse"


def test_without_enough_answered_requests_every_skill_stays_plain():
    # A backend that never answers must not make every shorter form a winner.
    result = ab_terse.score(ITEMS, {"plain": ["?"] * 6, "terse": ["?"] * 6}, SKILLS, TERSE)
    assert result["compared"] == 0 and uses(result) == {"alpha": "plain", "beta": "plain"}
    one_beta = ["alpha", "alpha", "alpha", "beta", "?", "none"]
    assert uses(ab_terse.score(ITEMS, {"plain": one_beta, "terse": one_beta}, SKILLS, TERSE))["beta"] == "plain"


def test_a_terse_form_longer_than_plain_never_wins():
    long = {"alpha": {"terse": "word " * 60}, "beta": {"terse": "Beta."}}
    assert uses(ab_terse.score(ITEMS, {"plain": RIGHT, "terse": RIGHT}, SKILLS, long)) == {"alpha": "plain", "beta": "terse"}


def test_a_request_answered_with_another_skill_counts_against_that_skill():
    result = ab_terse.score(ITEMS, {"plain": RIGHT, "terse": ["alpha", "beta", "alpha", "beta", "beta", "none"]},
                            SKILLS, TERSE)
    rows = {r["skill"]: r for r in result["per_skill"]}
    assert rows["beta"]["terse_wrong"] == 1 and rows["alpha"]["terse_hits"] == 2
    assert rows["alpha"]["use"] == "plain" and rows["beta"]["use"] == "plain"


def test_answers_are_cached_per_model(tmp_path):
    calls = []

    def ask(prompt):
        calls.append(prompt)
        return '{"1": "alpha"}'

    items = [{"prompt": "a1", "expect": "alpha"}]
    variants = {"plain": "- alpha: A."}
    ab_terse.run(items, variants, ask, tmp_path, "model one")
    ab_terse.run(items, variants, ask, tmp_path, "model one")
    ab_terse.run(items, variants, ask, tmp_path, "model two")
    assert len(calls) == 2


def test_held_out_requests_never_decide(tmp_path):
    triggers = tmp_path / "evals" / "triggers"
    triggers.mkdir(parents=True)
    (triggers / "alpha.yml").write_text('skill: alpha\nshould_trigger: ["t1"]\nshould_not_trigger: ["n1"]\n', encoding="utf-8")
    (triggers / "ghost.yml").write_text('skill: ghost\nshould_trigger: ["g1"]\nshould_not_trigger: []\n', encoding="utf-8")
    for folder, prompt in (("dev", "d1"), ("heldout", "h1")):
        (tmp_path / "evals" / folder).mkdir()
        (tmp_path / "evals" / folder / "set.yml").write_text(f'- prompt: "{prompt}"\n  expect: alpha\n', encoding="utf-8")
    decide = [it["prompt"] for it in ab_terse.decision_requests(tmp_path, {"alpha"})]
    measure = [it["prompt"] for it in ab_terse.measure_requests(tmp_path, {"alpha"})]
    assert decide == ["t1", "n1", "d1"] and measure == ["h1"]


def test_a_write_keeps_the_file_byte_for_byte_when_nothing_changes(tmp_path):
    path = tmp_path / "terse.yml"
    text = '# header\n\n- skill: alpha\n  source: "000000000000"\n  terse: "Say \\"hi\\"."\n  use: terse\n'
    path.write_text(text, encoding="utf-8")
    ab_terse.write_terse(path, {})
    assert path.read_text(encoding="utf-8") == text


def library(tmp_path: Path) -> Path:
    triggers = tmp_path / "evals" / "triggers"
    triggers.mkdir(parents=True)
    (triggers / "alpha.yml").write_text('skill: alpha\nshould_trigger: ["t1", "t2"]\nshould_not_trigger: ["n1"]\n',
                                        encoding="utf-8")
    for folder, prompt in (("dev", "d1"), ("heldout", "h1")):
        (tmp_path / "evals" / folder).mkdir()
        (tmp_path / "evals" / folder / "set.yml").write_text(f'- prompt: "{prompt}"\n  expect: alpha\n', encoding="utf-8")
    return tmp_path


@pytest.fixture
def main_run(tmp_path, monkeypatch):
    """main() over a one-skill library, with a fake model; returns (calls, written)."""
    alpha = SkillInfo("alpha", "A long plain description of the alpha skill and when to use it.", "general", None)
    monkeypatch.setattr(ab_terse, "content_root", lambda: library(tmp_path))
    monkeypatch.setattr(ab_terse, "discover", lambda root: [alpha])
    monkeypatch.setattr(ab_terse, "load_terse", lambda path: {
        "alpha": {"terse": "Alpha.", "source": ab_terse.description_hash(alpha.description)}})
    calls, written = [], []
    monkeypatch.setattr(ab_terse, "write_terse", lambda path, use: written.append(use))
    return calls, written


def fake_model(calls, wrong=lambda variant, held_out: False):
    """A model that answers every request right, except where `wrong(variant, held_out)` says to pick `beta`."""
    def run(items, variants, ask, cache, identity):
        prompts = [it["prompt"] for it in items]
        calls.append(prompts)
        held_out = "h1" in prompts
        return {v: ["beta" if wrong(v, held_out) else it.get("expect", "none") for it in items] for v in variants}
    return run


def test_held_out_requests_only_ever_check_the_selected_listing(main_run, monkeypatch):
    calls, written = main_run
    monkeypatch.setattr(ab_terse, "run", fake_model(calls))
    assert ab_terse.main(["--backend", "openai", "--model", "m", "--write"]) == 0
    first = next(i for i, c in enumerate(calls) if "h1" in c)
    assert all("h1" not in c for c in calls[:first]) and all(c == ["h1"] for c in calls[first:])
    assert written == [{"alpha": "terse"}]


def test_a_selected_listing_that_fails_on_held_out_is_never_written(main_run, monkeypatch):
    calls, written = main_run
    monkeypatch.setattr(ab_terse, "run", fake_model(calls, lambda v, held_out: held_out and v != "plain"))
    assert ab_terse.main(["--backend", "openai", "--model", "m", "--write"]) == 1
    assert written == []


@pytest.mark.parametrize(("wrong_on_decide", "selected", "use"), [
    ({"mixed"}, "terse", "terse"),             # a mixed listing that does worse loses to all terse
    ({"terse"}, "mixed", "plain"),             # alpha lost on its own, so mixed keeps it plain
    ({"terse", "mixed"}, "plain", "plain"),    # neither beats plain
])
def test_the_whole_listing_is_judged_on_the_decide_set(main_run, monkeypatch, capsys, wrong_on_decide, selected, use):
    calls, written = main_run
    monkeypatch.setattr(ab_terse, "run", fake_model(calls, lambda v, held_out: not held_out and v in wrong_on_decide))
    assert ab_terse.main(["--backend", "openai", "--model", "m", "--json", "--write"]) == 0
    assert json.loads(capsys.readouterr().out)["selected"] == selected
    assert written == [{"alpha": use}]


def test_write_refuses_a_run_where_most_requests_went_unanswered(main_run, monkeypatch):
    calls, written = main_run
    def run(items, variants, *rest):
        calls.append([it["prompt"] for it in items])
        return {v: ["?"] * len(items) for v in variants}

    monkeypatch.setattr(ab_terse, "run", run)
    assert ab_terse.main(["--backend", "openai", "--model", "m", "--write"]) == 1
    assert written == [] and calls and all("h1" not in c for c in calls)   # the held-out phase never ran


@pytest.mark.parametrize("unanswered", ["held-out", "mixed"])
def test_nothing_is_written_when_a_later_phase_went_unanswered(main_run, monkeypatch, unanswered):
    calls, written = main_run

    def run(items, variants, *rest):
        held_out = any(it["prompt"] == "h1" for it in items)
        gone = held_out if unanswered == "held-out" else not held_out and any(v.startswith("mixed") for v in variants)
        return {v: ["?" if gone else it.get("expect", "none") for it in items] for v in variants}

    monkeypatch.setattr(ab_terse, "run", run)
    assert ab_terse.main(["--backend", "openai", "--model", "m", "--write"]) == 1
    assert written == []


def test_repeats_must_be_at_least_one(main_run):
    with pytest.raises(SystemExit):
        ab_terse.main(["--backend", "openai", "--model", "m", "--repeats", "0", "--write"])


def test_repeated_answers_to_one_request_are_not_more_evidence():
    items = [{"prompt": "b1", "expect": "beta"}] * 3
    answers = {"plain": ["beta"] * 3, "terse": ["beta"] * 3}
    result = ab_terse.score(items, answers, SKILLS, TERSE, evidence=ab_terse.MIN_EVIDENCE * 3)
    assert {r["skill"]: r["use"] for r in result["per_skill"]}["beta"] == "plain"
