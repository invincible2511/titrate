"""Accuracy guard: Burette must keep its measured quality on the real library's trigger cases.

The figures are out-of-sample: each request is hidden from the router's example vocabulary before it is routed, so
a change that hurts how the router generalises fails here. Floors sit a little below the values measured when the
thresholds were chosen (precision 0.855, recall 0.376, top-3 0.748, false fire 0.010). Raise them as it improves.
"""

import sys
from pathlib import Path

import pytest

from titrate.skills import content_root

MIN_PRECISION = 0.80
MIN_RECALL = 0.33
MIN_TOP3 = 0.70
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
