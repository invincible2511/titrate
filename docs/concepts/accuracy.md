# How accuracy is measured

Claims about AI tooling are cheap. Titrate's accuracy figures come from tests anyone can rerun, and tests fail if they get worse.

## The test data

Both sets live in [ai-skills-library](https://github.com/invincible2511/ai-skills-library) under `evals/`.

- **Trigger cases** (`evals/triggers/`): for every skill, at least twelve requests that should load it (half of them short) and six or more near misses that should not, many aimed at the skills it is most often confused with. A near miss sounds related but needs a different skill, or no skill.
- **Held-out set** (`evals/heldout/`): 264 requests written independently, by a different model that never saw the trigger cases. Two per skill, plus 60 everyday requests that need no skill at all. These are never used to tune the router.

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
| Precision | 91.4% | 85.8% |
| Recall | 62.6% | 53.4% |
| Top-3 | 89.7% | 86.3% |
| Fires on everyday requests that need no skill | 6.7% (4 of 60) | 6.7% |

The gain comes from more example requests per skill, clearer descriptions and removing two overlapping skills, not from tuning on this set.

On the trigger cases, measured out of sample (each request is hidden from Burette's examples before it is routed): precision 90.1%, recall 46.1%, top-3 83.9%, and 1.3% of near misses load the skill. These cases deliberately include very short, vague requests, which is why recall is lower here.

Before example requests were added, Burette matched only rare words from skill names, and recall on the trigger cases was about 11%.

## What the numbers mean in practice

- When a hint appears, it is right about nine times in ten.
- About six in ten requests that need a skill get an automatic hint. The rest get no hint, which costs nothing; through MCP, the right skill is still in the top three about 90% of the time.
- Short requests ("help me say no to this") are the hardest: a few words rarely say which of 100 skills is meant. Adding more example requests per skill is the most effective way to improve this.

## Rerun the numbers

From a checkout:

```bash
python tools/eval_router.py                              # trigger cases, out of sample
python tools/eval_router.py --heldout library/evals/heldout
python tools/audit_skills.py                             # per skill: cost, pass or fail, confused pairs
python -m pytest -q tests/test_accuracy.py tests/test_audit.py   # the regression guards
```

## The skill audit

`tools/audit_skills.py` checks every skill on requests the router never learned from. A skill passes when:

- its trigger requests put it among the top three candidates at least two times in three;
- at most one of its near misses loads it;
- at least half of its held-out requests put it among the top three.

The audit also lists the pairs of skills most often confused with each other, such as two debugging skills that cover the same ground. Those pairs get sharper descriptions, more example requests, or are merged. Every CI run shows the audit on its summary page, and a test fails if fewer skills pass than before.
