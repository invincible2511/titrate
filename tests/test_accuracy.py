"""Accuracy guard: Burette must keep its measured quality on the real library's trigger cases.

The figures are out-of-sample: each request is hidden from the router's example vocabulary before it is routed, so
a change that hurts how the router generalises fails here. Floors sit a little below the values measured when the
example requests were doubled (precision 0.890, recall 0.455, top-3 0.827, false fire 0.011). Raise them as it improves.
"""

import sys
from pathlib import Path

import pytest

from titrate.skills import content_root

MIN_PRECISION = 0.86
MIN_RECALL = 0.42
MIN_TOP3 = 0.79
MAX_FALSE_FIRE = 0.02


@pytest.fixture(scope="module")
def result():
    root = content_root()
    triggers = root / "evals" / "triggers"
    if not triggers.is_dir():
        pytest.skip("library trigger cases not available")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_router

    return eval_router.evaluate(root, eval_router.load_cases(triggers))


def test_every_skill_has_trigger_cases(result):
    assert result["skills_without_cases"] == []


def test_hints_are_usually_right(result):
    assert result["precision"] >= MIN_PRECISION


def test_hints_cover_enough_requests(result):
    assert result["recall"] >= MIN_RECALL


def test_right_skill_is_usually_a_top_candidate(result):
    assert result["top3"] >= MIN_TOP3


def test_near_misses_rarely_load_a_skill(result):
    assert result["false_fire_rate"] <= MAX_FALSE_FIRE


# The held-out set was written independently and is never used for tuning, so it is the fairest check of how the
# router handles wording it has never seen. The floors are the 0.3.0 release (precision 0.858, recall 0.534,
# top-3 0.863), so no release can be less accurate than that one. Measured with twelve examples per skill:
# precision 0.906, recall 0.618, top-3 0.897, fires on 4 of 60 no-skill requests (0.067).
HELDOUT = Path(__file__).resolve().parent.parent / "library" / "evals" / "heldout"
HELDOUT_MIN_PRECISION = 0.858
HELDOUT_MIN_RECALL = 0.534
HELDOUT_MIN_TOP3 = 0.863
HELDOUT_MAX_NO_SKILL_FIRE = 0.10


@pytest.fixture(scope="module")
def heldout():
    if not HELDOUT.is_dir():
        pytest.skip("library held-out set not available")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_router

    from titrate.router import build_index, discover, load_examples

    root = content_root()
    return eval_router.evaluate_heldout(build_index(discover(root), load_examples(root)),
                                        eval_router.load_heldout(HELDOUT))


def test_heldout_hints_are_usually_right(heldout):
    assert heldout["precision"] >= HELDOUT_MIN_PRECISION


def test_heldout_finds_at_least_as_many_as_0_3_0(heldout):
    assert heldout["recall"] >= HELDOUT_MIN_RECALL


def test_heldout_right_skill_is_usually_a_top_candidate(heldout):
    assert heldout["top3"] >= HELDOUT_MIN_TOP3


def test_heldout_everyday_requests_rarely_load_a_skill(heldout):
    assert heldout["fired_on_no_skill_requests"] <= HELDOUT_MAX_NO_SKILL_FIRE
