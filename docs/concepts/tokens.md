---
title: "What AI skills cost in tokens"
description: "What AI skills cost in tokens: listing 129 skills takes about 14,400 tokens every session, Titrate's MCP tools about 300 and its hook none."
---

# Token costs

Every word in an AI tool's context costs tokens: money on paid plans, speed and attention on all of them. Skills add to that context, and how they are added makes a large difference.

## Three ways to give an AI tool skills

| Way | What the AI sees every session | Cost with 129 skills |
|---|---|---|
| **List every skill up front** (how most collections work) | each skill's name and description, in full | about 14,400 tokens |
| **Titrate's router hook** | nothing, until a request needs a skill; then one short line | 0, plus about 90 per hint |
| **Titrate's MCP tools** | two small tool definitions; skills only when the AI asks | about 300 |

Some tools limit the list. Claude Code gives it 1% of the model's context window by default, and when the skills do not fit, it [leaves out the descriptions](https://code.claude.com/docs/en/skills) of those you use least. You then pay less than the full amount, but a skill without its description is hard for the model to choose.

A hint names the skill, says what it does and where it is. When no skill stands out, the line with possible skills has only names and one folder: about 60 tokens. (Until 0.9.0 this page put a hint at 40 tokens. That was an estimate and too low; `titrate doctor` now measures the real lines.)

A full list grows with every skill added. The router and MCP tools stay flat: Titrate can offer hundreds of skills for the same standing cost as a handful.

When a skill is actually used, its full instructions are read: a median of about 1,900 tokens, measured with the library's `tools/measure.py`. That cost is the same however the skill was found; the difference is that Titrate never pays it for skills you do not use.

## Terse descriptions

Some tools can only work by listing skills: a plugin or a skills folder, for example. For them, every skill also has a terse description of at most 30 words, kept in ai-skills-library's `terse/descriptions.yml`.

In 0.4.0, listing every terse form would have cost about 4,700 tokens instead of about 11,500. But a shorter description only helps if the AI still picks the right skill, so terse forms are used only after they pass an A/B test, `tools/ab_terse.py`:

- A model chooses skills for the trigger and dev requests from three whole listings: all plain, all terse, and terse only for the skills whose short form did at least as well on its own. Each listing is asked three times and the results averaged, since a model's picks vary a little from run to run.
- The most accurate of the two shorter listings is selected, if it is at least as accurate as all plain.
- The held-out set then checks the selected listing against plain. It never chooses anything: it is a pass or fail gate.

A full run with Claude Haiku answered every request:

| Listing | Trigger and dev requests (864) | Held-out requests (293) | Tokens |
|---|---|---|---|
| All plain | 91.5% | 99.1% | about 11,500 |
| All terse | 92.9% | 97.4% | about 4,700 |
| Terse where each won alone | 92.0% | | about 6,900 |

All terse was selected but failed the held-out check, by about five requests in 293. So every skill keeps its plain description, and `titrate doctor` shows a terse cost only once some forms pass. One caveat: the held-out requests were written from the plain descriptions, so they may share wording with them. If a description changes, its terse form is flagged as out of date until it is rewritten and tested again.

Run the test with your own model: `python tools/ab_terse.py --help`.

## See your own numbers

```bash
titrate doctor
```

It measures these costs from the skills you have, using an estimate of four characters per token. See [Check your token costs](../how-to/check-costs.md).

## Why not compress skills into codes?

It is tempting to squeeze descriptions into symbols or shorthand. We measured one skill description written five ways with OpenAI's open o200k tokenizer (other models' tokenizers differ in detail, not in direction):

| Format | Tokens |
|---|---|
| Plain English | 92 |
| Terse English | 45 |
| Symbols and maths notation | 55 |
| Base64 "binary" | 400 |

Tokenizers are built for ordinary language, so codes often cost more, and they lose the everyday words people type, which matching depends on. Terse English is the efficient form, and a router that keeps skills out of the context until needed beats any compression.
