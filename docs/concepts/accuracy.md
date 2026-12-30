---
description: "How often Titrate picks the right AI skill, measured on 388 held-out requests, with the method, the full results and commands to rerun the tests."
---

# How accuracy is measured

Claims about AI tooling are cheap. Titrate's accuracy figures come from tests anyone can rerun, and tests fail if they get worse.

## The test data

All sets live in [ai-skills-library](https://github.com/invincible2511/ai-skills-library) under `evals/`.

- **Trigger cases** (`evals/triggers/`): for every skill, at least twelve requests that should load it (half of them short) and six or more near misses that should not, many aimed at the skills it is most often confused with. A near miss sounds related but needs a different skill, or no skill. Burette learns from the requests that should load a skill.
- **Dev set** (`evals/dev/`): 350 requests written by different models that never saw the trigger cases, at least two per skill, plus 60 everyday requests that need no skill. Burette never learns from them, but they may inform decisions, such as which skills to sharpen, so over time they can flatter the router.
- **Held-out set** (`evals/heldout/`): 388 requests written from the skill descriptions alone, by a writer that never saw any example request. One to three per skill, plus 34 everyday requests that need no skill. Requests too close to a trigger case or dev request were removed, as were a few whose expected skill a review found debatable; none were rewritten. This set is only ever used to measure, never to decide anything. The 50 requests for the 20 skills added in 0.7.0 were written the same way, by a different model, from their descriptions alone, and so were the 45 for the nine skills added in 0.12.0.
- **Short sets** (`evals/dev/short/` and `evals/heldout/short/`, new in 0.10.0): requests of about three to nine words, two per skill, and everyday messages that need none, such as "thanks, looks good" or "what time is it". Two different models wrote them from the skill descriptions alone. The first may inform decisions, the second only measures.
- **Notes set** (`evals/heldout/notes/`, new in 0.10.0): 103 everyday requests that need no skill, with notes on the same line, such as "Spell check this" followed by a client's feedback. It only measures.

## The measures

| Measure | Question it answers |
|---|---|
| **Precision** | When Burette suggests a skill, how often is it the right one? |
| **Recall** | Of the requests that need a skill, how many get the right automatic hint? |
| **Shown** | How often does the hook name the right skill, in a hint or in its line of possible skills? |
| **Top-3** | How often is the right skill among Burette's three best candidates (the path MCP tools use)? |
| **False fire** | How often does a near miss, or an everyday request, load a skill it should not? |

## Results

On the held-out set, the fairest test:

| Measure | Now | In 0.3.0 |
|---|---|---|
| Precision | 97.9% | 97.9% |
| Recall | 77.4% | 71.4% |
| Top-3 | 97.7% | 97.7% |
| Fires on everyday requests that need no skill | 0% (0 of 34) | 0% |

Between 0.4.0 (precision 97.5%, recall 74.5%, top-3 98.5% on 293 requests) and 0.7.0, 20 skills and 50 held-out requests for them were added. On the 41 requests for the 17 skills added last: precision 97.2%, recall 85.4%, top-3 100%. On the 302 older ones: precision 96.6%, recall 73.9%, top-3 97.4%, so a few older requests now meet a new skill that shares their words, such as a cover letter to a hiring manager and the new job description skill.

On short requests that the router was never tuned on (248 that need a skill, 230 before 0.12.0, and 493 that need none):

| Measure | 0.12.0 | 0.10.0 | 0.9.0 |
|---|---|---|---|
| Right skill shown | 69.0% | 64.3% | 31.7% |
| Right skill among those shown, when anything is | 99.4% | 98.7% | 97.3% |
| Something shown for messages that need no skill | 2.0% (10 of 493) | 1.2% (6 of 493) | 0.6% (3 of 493) |

In 0.12.0 more short requests are shown the right skill, because both spellings of a word count as one and 23 skills got more examples in everyday words. The price is a few more lines nobody needs: with nine more skills, more messages share words with one of them.

The gain in 0.10.0 came from the [line of possible skills](how-burette-works.md#when-it-is-unsure). Clear hints kept their thresholds from 0.9.0 then. On the longer held-out requests the right skill is now shown for 87.0%, and 3 of the 34 that need no skill get a line. These sets were measured with several versions of the rule before the release. Each version was chosen on the dev requests and only judged here, but a set that is looked at more than once can flatter a little. In 0.12.0 it also decided something once: a stricter rule, which looked good on the dev requests, was dropped because here it lost 12 right skills to avoid one unneeded line.

Pasted text used to hide the request: with a query, a log or an email pasted in, chance matches in it could outweigh your own words. Burette now asks about the lines of a message one by one. On the short dev requests, with five kinds of pasted text on the lines below or code after a colon, the right skill is shown as often as without it.

Notes on the same line as the request are harder, because nothing marks where the request ends. Burette now takes a short opening as the request, so what follows it counts for little. The notes set was first measured when the rule was chosen (18 of 103), and once more after a code review had corrected it:

| Measure | 0.12.0 | 0.10.0 | 0.9.0 |
|---|---|---|---|
| A skill suggested although none is needed | 18.4% (19 of 103) | 16.5% (17 of 103) | 58.3% (60 of 103) |

So about one in five such messages still gets a line it does not need, more often when the notes come first. Put the notes on a new line and they no longer count. In 0.10.0 the price was a slightly lower share of clear hints on long requests: 64.6% on the dev set instead of 66.1%.

On the dev set:

| Measure | Now | In 0.3.0 |
|---|---|---|
| Precision | 93.6% | 85.8% |
| Recall | 70.3% | 53.4% |
| Top-3 | 97.9% | 84.8% |
| Fires on everyday requests that need no skill | 3.3% (2 of 60) | 6.7% |

The dev requests chose which skills got more examples in 0.12.0, so these figures flatter the router more than before. The gain comes from more example requests per skill, clearer descriptions and removing two overlapping skills. The held-out requests are plainer than the dev requests, which is why every figure is higher there; the comparison that matters is now against 0.3.0 on the same set.

On the trigger cases, measured out of sample (each request is hidden from Burette's examples before it is routed): precision 87.8%, recall 43.6%, top-3 82.2%, and 1.0% of near misses load the skill. These cases deliberately include very short, vague requests, which is why recall is lower here.

Before example requests were added, Burette matched only rare words from skill names, and recall on the trigger cases was about 11%.

## What the numbers mean in practice

These use the harder dev set, so they are the cautious reading:

- When a hint appears, it is right about nine times in ten.
- About seven in ten requests that need a skill get a clear hint, and more get a line of possible skills. For the rest nothing is added, which costs nothing; through MCP, the right skill is still in the top three more than 90% of the time.
- Short requests are the hardest: a few words rarely say which of more than 100 skills is meant. Most get possible skills rather than a clear hint, and the vaguest ("help me say no to this") get nothing. Adding more example requests per skill is the most effective way to improve this.

## Rerun the numbers

From a checkout:

```bash
python tools/eval_router.py                              # trigger cases, out of sample
python tools/eval_router.py --heldout library/evals/dev
python tools/eval_router.py --heldout library/evals/heldout
python tools/eval_router.py --heldout library/evals/heldout/short
python tools/eval_router.py --heldout library/evals/heldout/notes
python tools/audit_skills.py                             # per skill: cost, pass or fail, confused pairs
python -m pytest -q tests/test_accuracy.py tests/test_audit.py   # the regression guards
```

## The skill audit

`tools/audit_skills.py` checks every skill on requests the router never learned from. A skill passes when:

- its trigger requests put it among the top three candidates at least two times in three;
- at most one of its near misses loads it;
- at least half of its dev requests put it among the top three.

The audit never reads the held-out set.

The audit also lists the pairs of skills most often confused with each other, such as two debugging skills that cover the same ground. Those pairs get sharper descriptions, more example requests, or are merged. Every CI run shows the audit on its summary page, and a test fails if fewer skills pass than before.

## Memory recall

When memory is on, the Claude Code hook points to at most three stored notes that clearly match a prompt, and AI tools can search the notes with `memory_search`. Both are measured on 120 invented notes and 150 prompts that were never used to tune them.

| Measure | Result |
|---|---|
| Recall: pointers that are right | 75.7% (56 of 74) |
| Prompts that should match nothing and got a pointer anyway | 4% (2 of 50) |
| `memory_search`: an expected note in the top 3 | 95% (95 of 100) |

The memory is the [Titrate Second Brain](https://github.com/invincible2511/titrate-second-brain) package, so its test lives there too: [how it is measured, every figure, and how to repeat it](https://invincible2511.github.io/titrate-second-brain/concepts/accuracy/).
