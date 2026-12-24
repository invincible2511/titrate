"""Memory recall guard on the independent set in tests/data/memory_eval/ (written blind, never used for tuning).

Floors are the values measured when the set was added, rounded down to three decimals (the fire rate ceiling rounded
up), so any change that makes recall or search worse on this set fails here. Do not tune thresholds to this set; if
a change improves the figures, raise the floors.
"""

import sys
from pathlib import Path

import pytest

MIN_PRECISION = 0.756      # 56 of 74 pointers were expected
MIN_RECALL = 0.518         # 56 of 108 expected notes pointed to
MIN_PROMPTS_POINTED = 0.540  # 54 of 100 prompts got an expected pointer
MAX_FIRE_RATE = 0.040      # 2 of 50 prompts that should match nothing got a pointer
MIN_HIT_AT_3 = 0.950
MIN_MRR = 0.901


@pytest.fixture(scope="module")
def result():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_memory

    return eval_memory.evaluate()


def test_the_whole_set_is_measured(result):
    t = result["recall"]["totals"]
    assert (result["notes"], t["hit_queries"], t["no_hit_queries"], t["expected_notes"]) == (120, 100, 50, 108)
    assert result["search"]["queries"] == 100


def test_pointers_are_usually_right(result):
    t = result["recall"]["totals"]
    assert t["pointers_right"] / t["pointers_shown"] >= MIN_PRECISION


def test_expected_notes_get_pointers(result):
    t = result["recall"]["totals"]
    assert t["pointers_right"] / t["expected_notes"] >= MIN_RECALL
    assert t["queries_with_expected_pointer"] / t["hit_queries"] >= MIN_PROMPTS_POINTED


def test_recall_stays_quiet_when_no_note_applies(result):
    t = result["recall"]["totals"]
    assert t["no_hit_queries_fired"] / t["no_hit_queries"] <= MAX_FIRE_RATE


def test_search_ranks_the_right_note_high(result):
    assert result["search"]["hit_at_3"] >= MIN_HIT_AT_3
    assert result["search"]["mrr"] >= MIN_MRR
