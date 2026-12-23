"""The skill audit on the real library: every skill is measured, and the number that pass never drops.

MIN_PASSING sits at the count measured after the example requests were doubled (90 of 102). Raise it as skills improve.
"""

import sys
from pathlib import Path

import pytest

from titrate.skills import content_root

MIN_PASSING = 90


@pytest.fixture(scope="module")
def result():
    root = content_root()
    if not (root / "evals" / "triggers").is_dir():
        pytest.skip("library trigger cases not available")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import audit_skills
    import eval_router

    heldout = root / "evals" / "heldout"
    return audit_skills.audit(root, eval_router.load_heldout(heldout) if heldout.is_dir() else [])


def test_every_skill_is_measured(result):
    assert result["skills"] == len(result["per_skill"])
    assert all(r["listing_tokens"] > 0 and r["should"] > 0 for r in result["per_skill"])
    assert result["listing_tokens"] == sum(r["listing_tokens"] for r in result["per_skill"])


def test_failing_skills_say_why(result):
    for r in result["per_skill"]:
        assert r["passes"] is (not r["reasons"])


def test_no_fewer_skills_pass(result):
    assert result["passing"] >= MIN_PASSING


def test_overlap_pairs_are_two_different_skills_most_confused_first(result):
    counts = [o["confusions"] for o in result["overlaps"]]
    assert counts == sorted(counts, reverse=True)
    assert all(len(set(o["skills"])) == 2 and o["skills"] == sorted(o["skills"]) for o in result["overlaps"])
