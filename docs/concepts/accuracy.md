---
description: "How often Titrate picks the right AI skill, measured on 343 held-out requests, with the method, the full results and commands to rerun the tests."
---

# How accuracy is measured

Claims about AI tooling are cheap. Titrate's accuracy figures come from tests anyone can rerun, and tests fail if they get worse.

## The test data

All three sets live in [ai-skills-library](https://github.com/invincible2511/ai-skills-library) under `evals/`.

- **Trigger cases** (`evals/triggers/`): for every skill, at least twelve requests that should load it (half of them short) and six or more near misses that should not, many aimed at the skills it is most often confused with. A near miss sounds related but needs a different skill, or no skill. Burette learns from the requests that should load a skill.
- **Dev set** (`evals/dev/`): 264 requests written by a different model that never saw the trigger cases, two per skill (four for two skills) plus 60 everyday requests that need no skill. Burette never learns from them, but they may inform decisions, such as which skills to sharpen, so over time they can flatter the router.
- **Held-out set** (`evals/heldout/`): 343 requests written from the skill descriptions alone, by a writer that never saw any example request. One to three per skill, plus 34 everyday requests that need no skill. Requests too close to a trigger case or dev request were removed, as were a few whose expected skill a review found debatable; none were rewritten. This set is only ever used to measure, never to decide anything. The 50 requests for the 20 skills added in 0.7.0 were written the same way, by a different model, from their descriptions alone.

## The measures

| Measure | Question it answers |
|---|---|
| **Precision** | When Burette suggests a skill, how often is it the right one? |
| **Recall** | Of the requests that need a skill, how many get the right automatic hint? |
| **Top-3** | How often is the right skill among Burette's three best candidates (the path MCP tools use)? |
| **False fire** | How often does a near miss, or an everyday request, load a skill it should not? |

## Results

On the held-out set, the fairest test:

| Measure | Now | In 0.3.0 |
|---|---|---|
| Precision | 96.7% | 97.9% |
| Recall | 75.4% | 71.4% |
| Top-3 | 97.7% | 97.7% |
| Fires on everyday requests that need no skill | 0% (0 of 34) | 0% |

Since 0.4.0 (precision 97.5%, recall 74.5%, top-3 98.5% on 293 requests), 20 skills and 50 held-out requests for them were added. On the 41 requests for the 17 skills added last: precision 97.2%, recall 85.4%, top-3 100%. On the 302 older ones: precision 96.6%, recall 73.9%, top-3 97.4%, so a few older requests now meet a new skill that shares their words, such as a cover letter to a hiring manager and the new job description skill.

On the dev set:

| Measure | Now | In 0.3.0 |
|---|---|---|
| Precision | 91.8% | 85.8% |
| Recall | 66.1% | 53.4% |
| Top-3 | 91.3% | 84.8% |
| Fires on everyday requests that need no skill | 6.7% (4 of 60) | 6.7% |

The gain comes from more example requests per skill, clearer descriptions and removing two overlapping skills. The held-out requests are plainer than the dev requests, which is why every figure is higher there; the comparison that matters is now against 0.3.0 on the same set.

On the trigger cases, measured out of sample (each request is hidden from Burette's examples before it is routed): precision 88.0%, recall 43.6%, top-3 82.4%, and 1.0% of near misses load the skill. These cases deliberately include very short, vague requests, which is why recall is lower here.

Before example requests were added, Burette matched only rare words from skill names, and recall on the trigger cases was about 11%.

## What the numbers mean in practice

These use the harder dev set, so they are the cautious reading:

- When a hint appears, it is right about nine times in ten.
- About six in ten requests that need a skill get an automatic hint. The rest get no hint, which costs nothing; through MCP, the right skill is still in the top three about 90% of the time.
- Short requests ("help me say no to this") are the hardest: a few words rarely say which of more than 100 skills is meant. Adding more example requests per skill is the most effective way to improve this.

## Rerun the numbers

From a checkout:

```bash
python tools/eval_router.py                              # trigger cases, out of sample
python tools/eval_router.py --heldout library/evals/dev
python tools/eval_router.py --heldout library/evals/heldout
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

When memory is on, the Claude Code hook points to at most three stored notes that clearly match a prompt, and AI tools can search the notes with `memory_search`. Both are measured on their own set.

### The set

`tests/data/memory_eval/` holds 120 invented notes and 150 prompts. It was written blind, from a short brief alone: its author never read the recall code, its tests or any real notes. It is only ever used to measure; no threshold, weight or word list has been tuned on it.

- The notes cover eight topics (deployment, database decisions, flaky test root causes, API conventions, on-call incidents, tooling preferences, security fixes, team agreements), 15 each, including near duplicates on different subjects and five pairs where a newer note replaces an older one.
- 100 prompts should point to one note (92) or two (8). They are paraphrased, never a note's title, and some are casual or misspelt.
- 50 prompts should point to nothing: everyday coding requests, general questions, and near misses that share words with notes (pool, cron, webhook, rollback, holiday) but are about something else.

The eval copies the notes into a throwaway store as global notes and runs every prompt through the hook as Claude Code calls it, each in a fresh session, so the once-per-session rule never hides a pointer. It calls `memory_search` as an AI tool does.

### Results

| Measure | Result |
|---|---|
| Precision: pointers shown that were expected | 75.7% (56 of 74) |
| Recall: expected notes that got a pointer | 51.9% (56 of 108) |
| Prompts that should match and got a right pointer | 54% (54 of 100) |
| Prompts that should match nothing and got a pointer anyway | 4% (2 of 50) |
| `memory_search`: an expected note in the top 3 | 95% (95 of 100) |
| `memory_search`: mean reciprocal rank | 0.901 |

No replaced note was ever pointed to; prompts that name the old approach got the newer note or nothing.

### What the numbers mean in practice

- When a pointer appears, it is right about three times in four. Of the 18 wrong pointers, 8 sat beside the right one, so only 8 of the 150 prompts showed pointers that were all wrong.
- About half of the prompts that need a note get a pointer to it. The rest get none, which costs nothing: the model can still search, and `memory_search` puts the right note in its top three 95% of the time, usually first.
- Requests that need no note rarely get a pointer: 2 of the 50 did (a React memory leak, which drew an incident note about a memory leak, and the meaning of HTTP 418, which drew the status code cheatsheet).
- Recall reads only a note's title, description and tags, and needs two prompt words there (three for a long prompt), one of them rare among the notes. Prompts that say the same thing in other words get no pointer, and words are matched as written, without stemming: "are we still doing bigserial ids" does not find "New tables use UUIDv7 primary keys", and "a float column for the price" does not find a note about prices and floating point. A note's description and tags are the place to add the words people use.
- Wrong pointers cluster in the API conventions topic, where many notes share words such as api, json, error and version.

### Rerun the numbers

```bash
python tools/eval_memory.py           # the report, with wrong pointers and search misses
python tools/eval_memory.py --json    # every figure and every miss
python -m pytest -q tests/test_memory_eval.py   # the regression guard
```

The test fails if any figure falls below the values above (rounded down) or the no-match rate rises above them. It takes a few seconds. The hook gives recall 150 ms; the eval lifts that to 5 seconds so a slow or busy machine cannot drop pointers and change the figures. On the machine that measured them every hook call finished within 150 ms (median about 25 ms, slowest about 100 ms), and the figures are the same with the real budget.

### Limits

- The notes are synthetic, written by one author, and the store is small. A real store has more notes and more varied wording, which changes which words count as rare.
- English only.
- Every note is global: project scoping, team notes and fading of unused notes are not exercised.
- Scoring is exact: a pointer counts only if it names an expected note, even when a related note would have helped (for example the on-call handoff checklist for "when does on call switch over to the next person", where the rotation schedule was expected).
