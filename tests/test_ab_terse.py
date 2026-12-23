"""The terse A/B runner: reading model replies and the per-skill decision rule (D9)."""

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
ITEMS = [{"prompt": "a1", "expect": "alpha"}, {"prompt": "a2", "expect": "alpha"},
         {"prompt": "b1", "expect": "beta"}, {"prompt": "n1", "avoid": "beta"}]


@pytest.mark.parametrize(
    ("plain", "terse", "alpha", "beta"),
    [
        # terse finds alpha just as often and beta's near miss stays clean: both terse
        (["alpha", "alpha", "beta", "none"], ["alpha", "alpha", "beta", "none"], "terse", "terse"),
        # terse loses an alpha hit: alpha stays plain
        (["alpha", "alpha", "beta", "none"], ["alpha", "none", "beta", "none"], "plain", "terse"),
        # terse loads beta on its near miss: beta stays plain
        (["alpha", "alpha", "beta", "none"], ["alpha", "alpha", "beta", "beta"], "terse", "plain"),
    ],
)
def test_terse_wins_only_with_fewer_tokens_no_fewer_hits_and_no_more_wrong_picks(plain, terse, alpha, beta):
    result = ab_terse.score(ITEMS, {"plain": plain, "terse": terse}, SKILLS, TERSE)
    use = {r["skill"]: r["use"] for r in result["per_skill"]}
    assert use == {"alpha": alpha, "beta": beta}


def test_only_requests_both_variants_answered_are_compared():
    plain, terse = ["alpha", "alpha", "beta", "none"], ["alpha", "?", "beta", "none"]
    result = ab_terse.score(ITEMS, {"plain": plain, "terse": terse}, SKILLS, TERSE)
    assert result["compared"] == 3
    assert {r["skill"]: r["use"] for r in result["per_skill"]}["alpha"] == "terse"
