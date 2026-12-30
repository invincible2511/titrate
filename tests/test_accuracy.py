"""Accuracy guard: Burette must keep its measured quality on the real library's trigger cases.

The figures are out-of-sample: each request is hidden from the router's example vocabulary before it is routed, so
a change that hurts how the router generalises fails here. Floors sit a little below the values measured when the
example requests were doubled (precision 0.890, recall 0.455, top-3 0.827, false fire 0.011). Raise them as it improves.
"""

import sys
import time
from pathlib import Path

import pytest

from titrate.match import suggest
from titrate.skills import content_root

MIN_PRECISION = 0.86
MIN_RECALL = 0.42
MIN_TOP3 = 0.79
MAX_FALSE_FIRE = 0.02
MAX_NAMED = 0.03   # near misses that a hint or a line of possible skills names; 0.018 in 0.10.0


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
#   dev      shown 0.850, right when shown 0.985, anything shown on 7 of 292 messages that need no skill
#   held-out shown 0.643, right when shown 0.987, anything shown on 6 of 493 (0.9.0: 3)
# 0.12.0, with nine new skills: held-out precision 0.979, recall 0.774, top-3 0.977; held-out short shown 0.690, right when
# shown 0.994, anything shown on 10 of 493.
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


@pytest.mark.parametrize(("name", "shown"), [("dev", 0.82), ("heldout", 0.62)])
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
    assert result["shown_on_no_skill_requests"] <= 0.03


def test_notes_on_the_same_line_rarely_bring_up_a_skill(library):
    folder = EVALS / "heldout" / "notes"
    if not folder.is_dir():
        pytest.skip("library heldout/notes set not available")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_router

    shown = [bool(suggest(library, e["prompt"])[0]) for e in eval_router.load_heldout(folder)]
    assert sum(shown) <= 0.2 * len(shown)   # 17 of 103 in 0.10.0, 60 with the rule of 0.9.0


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


PASTES = ["\nselect * from orders o join users u on o.user_id = u.id where lower(u.name) = 'x'",
          ": const x = items.filter(i => i.active).map(i => i.name).sort()",
          "\n\nDear team, the quarterly numbers are in and we missed the target by four percent because two deals moved. "
          "Please send me your updated forecast by Friday so that I can prepare the slides for the board meeting next week.",
          ' <pasted_content id="1">\nWARN queue length 812\nERROR connection refused after 3 retries\n</pasted_content>']


def _names(hits):
    return [h.name for h in hits]


@pytest.fixture(scope="module")
def library():
    from titrate.router import build_index, discover, load_examples

    root = content_root()
    return build_index(discover(root), load_examples(root))


@pytest.mark.parametrize("paste", PASTES)
def test_pasted_text_changes_nothing(library, paste):
    asked = suggest(library, "make this SQL query faster")
    pasted = suggest(library, "make this SQL query faster" + paste)
    assert _names(asked[0]) == _names(pasted[0]) == ["sql-pro"]
    assert suggest(library, "thanks, looks good" + paste)[0] == []


def test_a_request_after_the_pasted_text_counts(library):
    for paste in PASTES[:3]:
        assert _names(suggest(library, paste.lstrip(": \n") + "\n\nmake this SQL query faster")[0]) == ["sql-pro"]


def test_a_request_spread_over_lines_still_gets_its_skill(library):
    text = "We are a team of five.\nOur backend is in Python.\nPlease design a REST API with FastAPI and Pydantic for orders.\nKeep it simple."
    assert "fastapi-expert" in _names(suggest(library, text)[0])


def test_a_sentence_with_a_colon_is_read_whole(library):
    text = "We are looking for a new warehouse manager and need the usual text for our site this week: a job description with must-have skills and salary range"
    assert _names(suggest(library, text)[0]) == ["writing-job-descriptions"]


NOTES = [": met the caterer about the venue, budget is 12k, photographer still open, invite list due next week",
         ". Met the caterer about the venue. Budget is 12k. Photographer still open. Invite list due next week",
         " - call the plumber, renew car insurance, dentist at 3, pick up the dry cleaning",
         ": Dear team, the quarterly numbers are in and we missed the target. Please send me your updated forecast by Friday",
         ": Deploy finished at noon, two users reported login problems, the database backup is running"]


@pytest.mark.parametrize("notes", NOTES)
def test_notes_on_the_same_line_change_nothing(library, notes):
    for request, skill in (("make this SQL query faster", "sql-pro"), ("write a job description for a warehouse manager", "writing-job-descriptions")):
        assert skill in _names(suggest(library, request + notes)[0])
    for request in ("shorten that a bit", "looks good, send it", "what time is it"):
        assert suggest(library, request + notes)[0] == []


def test_notes_on_the_same_line_do_little_on_many_requests(library):
    folder = EVALS / "dev" / "short"
    if not folder.is_dir():
        pytest.skip("library dev/short set not available")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_router

    cases = [(e["prompt"].rstrip(".?! "), e["expect"]) for e in eval_router.load_heldout(folder)][::4]
    asked = [(r, e) for r, e in cases if e != "none"]
    alone = sum(e in _names(suggest(library, r)[0]) for r, e in asked)
    noted = [(e, _names(suggest(library, r + NOTES[i % len(NOTES)])[0])) for i, (r, e) in enumerate(cases)]
    assert sum(e in names for e, names in noted) >= 0.9 * alone > 0
    assert sum(bool(names) for e, names in noted if e == "none") <= 0.1 * (len(cases) - len(asked))


@pytest.mark.parametrize("before", ["Hi Claude. ", "Thanks, that works. ", "Quick question: ", "Good morning! ", "Ok great, next one. ", "Hi, ", "Hi Claude, ",
                                    "Hello there! ", "Ok, ", "Thanks, one more thing: ", "Hey ", "Hi,\n", "Hi\n\n"])
def test_a_greeting_before_the_request_changes_nothing(library, before):
    for request, skill in (("make this SQL query faster", "sql-pro"), ("write a job description for a warehouse manager", "writing-job-descriptions")):
        assert skill in _names(suggest(library, before + request)[0])
        assert skill in _names(suggest(library, before + request + NOTES[0])[0])
    assert suggest(library, before + "what time is it")[0] == []


def test_a_skill_named_outright_counts_whatever_follows(library):
    assert _names(suggest(library, "Shorten this: met the caterer, budget is 12k, photographer still open. Use sql-pro for it.")[0])[:1] == ["sql-pro"]


def test_a_word_in_the_notes_that_is_also_a_skill_does_not_name_it(library):
    assert suggest(library, "Shorten this: met the SEO agency on Tuesday, invoice is still open, dentist at 3")[0] == []


def test_a_semicolon_joins_background_and_request(library):
    text = "Our audit found missing calibration records; write the non-conformance, containment, and follow-up plan."
    assert _names(suggest(library, text)[0]) == ["quality-nonconformance"]


QUERY_NOTES = "the postgres query plan shows a sequential scan on orders, the index is missing and the query is slow"


@pytest.mark.parametrize("opening", ["Proofread this: ", "Hi, proofread this: ", "ok, summarize this: ", "Try again: ", "What do you think - ",
                                     "Keep it simple: "])
def test_an_opening_that_hands_over_to_notes_is_the_request(library, opening):
    assert suggest(library, opening + QUERY_NOTES)[0] == []


JOB = "write a job description for a warehouse manager with must-have skills and salary range"


@pytest.mark.parametrize("lead", ["Task: ", "Here is the task: ", "My request: ", "Please help: ", "Urgent - ", "Actually - ", "Quick one - ", "For work - ",
                                  "Next step - ", "Let me try again: ", "New one: ", "Second try: ", "Client project - "])
def test_a_few_words_that_introduce_the_request_do_not_hide_it(library, lead):
    assert "writing-job-descriptions" in _names(suggest(library, lead + JOB)[0])
    if lead in ("Task: ", "Urgent - ", "For work - "):   # known lead-ins need no verb after them
        assert "writing-job-descriptions" in _names(suggest(library, lead + JOB.replace("write", "We need"))[0])
    assert suggest(library, lead + "what time is it")[0] == []


@pytest.mark.parametrize("text", ["This query crawls. Please add the right index and look at the plan.", "This Dockerfile fails. Can you help?"])
def test_a_short_sentence_about_the_problem_counts(library, text):
    assert suggest(library, text)[0]


@pytest.mark.parametrize("greeting", ["", "Hi,\n", "Hi Claude,\n", "Hello there,\n\n"])
def test_a_greeting_on_its_own_line_does_not_let_pasted_text_win(library, greeting):
    paste = "\n\nMeeting minutes from the project kickoff, action items and decisions, agenda for the next meeting\nBest,\nTom"
    assert _names(suggest(library, greeting + "make this SQL query faster" + paste)[0]) == ["sql-pro"]


@pytest.mark.parametrize("reply", ["What do you think?", "Looks good, thanks!", "Try again"])
def test_a_reply_above_a_long_paste_brings_up_nothing(library, reply):
    paste = ("Yesterday the postgres query plan showed a sequential scan on the orders table because the index is missing, the query is slow for "
             "every customer, and the team spent the whole afternoon looking at locks and vacuum settings before somebody found the reason.")
    assert suggest(library, f"{reply}\n\n{paste}")[0] == []


def test_a_request_is_not_taken_for_a_lead_in(library):
    for text in ("Translate to French: Please review the pull request before Friday, the tests are missing and the code is hard to read",
                 "Project update: " + QUERY_NOTES):
        assert suggest(library, text)[0] == []


@pytest.mark.parametrize("opening", ["Hey summarize: ", "Hi translate: "])
def test_a_one_word_request_after_a_greeting_is_not_a_name(library, opening):
    assert suggest(library, opening + QUERY_NOTES)[0] == []


@pytest.mark.parametrize("question", ["Can you make this SQL query faster?", "(Can you make this SQL query faster?)", "Could you make this SQL query faster?"])
def test_a_question_after_the_notes_counts(library, question):
    assert _names(suggest(library, "Shorten this. We run a shop and orders grew a lot last year. " + question)[0]) == ["sql-pro"]


def test_a_clear_question_beats_a_possible_match_from_the_opening(library):
    text = "Make this SQL query faster. Also, can you write a job description for a warehouse manager with must-have skills and salary range?"
    assert suggest(library, text)[1] and "writing-job-descriptions" in _names(suggest(library, text)[0])


def test_a_request_after_a_lot_of_background_counts(library):
    background = " ".join(f"The {a} arrived on {b} and we stored it behind the old {c} near the door." for a, b, c in zip(
        "sofa lamp piano tent canoe kettle drum ladder mirror carpet barrel anchor".split(),
        "Monday Tuesday Friday Sunday Monday Tuesday Friday Sunday Monday Tuesday Friday Sunday".split(),
        "shed barn fence garage gate stable tower wall hut silo mill pond".split()))
    assert "sql-pro" in _names(suggest(library, background + " Please make this SQL query faster.")[0])


def test_a_long_first_paragraph_does_not_hide_the_request(library):
    first = "We moved into the new building last month and the team is still finding its feet, with boxes in every corner and a lift that stops. " * 3
    assert _names(suggest(library, first + "\n\nmake this SQL query faster")[0]) == ["sql-pro"]


@pytest.mark.parametrize("around", ["Hello there,\n\n{}", "We are a small team.\n{}\nKeep it short and simple.", "Hi Claude,\n{}\nThanks a lot!"])
def test_a_request_between_other_lines_counts(library, around):
    for request, skill in (("make this SQL query faster", "sql-pro"),
                           ("please write a job description for a warehouse manager with must-have skills", "writing-job-descriptions")):
        assert skill in _names(suggest(library, around.format(request))[0])
    assert suggest(library, around.format("that looks right to me"))[0] == []


def test_a_request_between_other_lines_is_found_as_often_as_alone(library):
    folder = EVALS / "dev" / "short"
    if not folder.is_dir():
        pytest.skip("library dev/short set not available")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import eval_router

    cases = [(e["prompt"], e["expect"]) for e in eval_router.load_heldout(folder) if e["expect"] != "none"][::3]
    alone = sum(e in _names(suggest(library, r)[0]) for r, e in cases)
    between = sum(e in _names(suggest(library, f"Hi Claude,\n{r}\nThanks a lot!")[0]) for r, e in cases)
    assert between >= 0.95 * alone > 0


@pytest.mark.parametrize("text", ["<pasted_content x>" * 5000, "abc def ghi" + "\n" * 100_000 + "short", "abc def ghi" + " " * 100_000 + "x",
                                  "2026 ERROR refused x(1) y(2)\n" * 20_000])
def test_a_huge_message_takes_no_time(library, text):
    start = time.perf_counter()
    suggest(library, text)
    assert time.perf_counter() - start < 3   # below 0.1 s; looking at all of it took up to 21 s


def test_text_between_paste_tags_is_told_apart():
    from titrate.match import _split

    assert _split('fix <pasted_content id="1">a</pasted_content> this <pasted_content>b</pasted_content id="1">') == ("fix \n this \n", "a b")
    assert _split("fix <pasted_content>a") == ("fix <pasted_content>a", "")


def test_a_short_message_needs_more_than_words_from_examples(library):
    # "human", "body" and "bones" are all in example requests for quizzes, but this asks for a fact
    assert suggest(library, "how many bones in adult human body")[0] == []
    assert "writing-quiz-questions" in _names(suggest(library, "write quiz questions about the human body")[0])
