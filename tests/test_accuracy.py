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
MAX_NAMED = 0.03   # near misses that a hint or a line of possible skills names; 0.019 in 0.10.0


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
    assert result["near_misses_named"] <= MAX_NAMED


# Two request sets the router never learns from. The dev set may inform decisions (which skills to sharpen), so it
# can flatter the router over time. The held-out set was written from the skill descriptions alone, never sees an
# example, and is used only to measure, so it is the fairest check of wording the router has never seen.
#
# Floors are the 0.3.0 release on the same requests, rounded down, so no release can be less accurate than that one,
# with two exceptions on the held-out set. Precision: 0.3.0 made 4 wrong hints and 0.4.0 makes 5 while giving 8 more
# right ones, so the floor (0.96) allows about three more wrong hints than today. No-skill fires: 0.3.0 fired on none
# of 34 and the floor allows one. On dev, no-skill fires stay at or below 0.3.0's 4 of 60.
#   dev      0.3.0: precision 0.858, recall 0.534, top-3 0.848   0.4.0: 0.906, 0.618, 0.892, fires on 4 of 60 none
#   held-out 0.3.0: precision 0.979, recall 0.714, top-3 0.977   0.4.0: 0.975, 0.745, 0.985, fires on 0 of 34 none
#   0.7.0, with three new skills and nine held-out requests for them (302 in all): dev 0.914, 0.623, 0.892;
#   held-out 0.970, 0.735, 0.978. Then 17 more skills (343 held-out requests): dev 0.918, 0.661, 0.913;
#   held-out 0.967, 0.754, 0.977. The floors stay at 0.3.0's figures.
#
# The short sets hold requests of three to nine words and everyday messages. What counts there is what the hook shows,
# a hint or a line of possible skills. Floors sit a little below 0.10.0 (0.9.0, with hints alone, showed the right one
# for 0.382 of dev and 0.317 of held-out):
#   dev      shown 0.790, right when shown 0.979, anything shown on 8 of 292 messages that need no skill
#   held-out shown 0.596, right when shown 0.979, anything shown on 13 of 493
EVALS = Path(__file__).resolve().parent.parent / "library" / "evals"
FLOORS = {
    "dev": {"precision": 0.858, "recall": 0.534, "top3": 0.848, "max_no_skill_fire": 0.067},
    "heldout": {"precision": 0.96, "recall": 0.714, "top3": 0.976, "max_no_skill_fire": 0.03},
}


@pytest.fixture(scope="module", params=sorted(FLOORS))
def measured(request):
    folder = EVALS / request.param
    if not folder.is_dir():
        pytest.skip(f"library {request.param} set not available")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_router

    from titrate.router import build_index, discover, load_examples

    root = content_root()
    result = eval_router.evaluate_heldout(build_index(discover(root), load_examples(root)),
                                          eval_router.load_heldout(folder))
    return result, FLOORS[request.param]


def test_unseen_hints_are_usually_right(measured):
    result, floor = measured
    assert result["precision"] >= floor["precision"]


def test_unseen_requests_find_at_least_as_many_as_0_3_0(measured):
    result, floor = measured
    assert result["recall"] >= floor["recall"]


def test_unseen_right_skill_is_usually_a_top_candidate(measured):
    result, floor = measured
    assert result["top3"] >= floor["top3"]


def test_unseen_everyday_requests_rarely_load_a_skill(measured):
    result, floor = measured
    assert result["fired_on_no_skill_requests"] <= floor["max_no_skill_fire"]


@pytest.mark.parametrize(("name", "shown"), [("dev", 0.75), ("heldout", 0.56)])
def test_short_requests_are_shown_the_right_skill(name, shown):
    folder = EVALS / name / "short"
    if not folder.is_dir():
        pytest.skip(f"library {name}/short set not available")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_router

    from titrate.router import build_index, discover, load_examples

    root = content_root()
    result = eval_router.evaluate_heldout(build_index(discover(root), load_examples(root)), eval_router.load_heldout(folder))
    assert result["shown"] >= shown and result["shown_precision"] >= 0.95
    assert result["shown_on_no_skill_requests"] <= 0.04


def test_chosen_packs_keep_the_same_scores_and_hints(tmp_path):
    # With only a few packs chosen, word weights must still come from every skill; otherwise a perfect match
    # scores far lower and the hint threshold is never reached.
    root = content_root()
    if not (root / "evals" / "triggers").is_dir():
        pytest.skip("library trigger cases not available")
    from titrate import router
    request = "write a marking rubric for my year 9 persuasive essay task"
    everything = router.load_index(root, cache=tmp_path / "all")
    teacher = router.load_index(root, cache=tmp_path / "teacher", packs=["teacher"])
    full = {h.name: h.score for h in router.candidates(everything, request, 3)}
    only = {h.name: h.score for h in router.candidates(teacher, request, 3)}
    assert only["creating-assessment-rubrics"] == full["creating-assessment-rubrics"]
    assert [h.name for h in router.route(teacher, request)] == ["creating-assessment-rubrics"]
    assert router.route(teacher, "help me write a firm email to my landlord about the heating") == []
