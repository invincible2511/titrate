---
description: "Titrate suggested the wrong skill, or none at all? See what it picked and send a short report that turns your request into a permanent test."
---

# Report a wrong skill

When Titrate suggests the wrong skill, or no skill when one clearly fits, a short report makes it better for everyone. Each report becomes a test request, so the router learns the wording and a later change cannot bring the mistake back unnoticed.

## 1. See what Titrate picked

```bash
titrate route --candidates "the request you typed"
```

This shows the best few skills and their scores, with nothing sent anywhere.

## 2. Open a report

Open a [Wrong skill or no skill](https://github.com/invincible2511/titrate/issues/new?template=wrong-skill.yml) issue and fill in:

- the request, rewritten without names, companies or other private details (issues are public);
- the output from step 1;
- the skill you expected, from `titrate list`, or `none`.

## What happens next

1. The request is added to the expected skill's trigger cases in [ai-skills-library](https://github.com/invincible2511/ai-skills-library): as a request that should load it, or as a near miss for the skill that loaded by mistake.
2. The [skill audit](../concepts/accuracy.md#the-skill-audit) and the accuracy tests run on it in CI.
3. If several reports point at the same pair of skills, their descriptions are sharpened or the skills are merged.

The fix ships in the next release. Reports are never added to the held-out set, which must stay independent of everything the router learns from or is tuned on.
