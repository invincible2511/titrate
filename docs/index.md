# Titrate

**Exactly enough context.** Titrate gives your AI tools tested skills that load only when a task needs them, so every session stays lean.

Most skill collections hand your AI tool a list of every skill at the start of every session. With 100 skills that costs about 11,600 tokens before you type a word, and the cost grows with every skill added. Titrate keeps that list out of the context. Its router, Burette, runs on your machine, reads each request, and points the AI to a skill only when one clearly fits.

| | Standing cost per session |
|---|---|
| Listing every skill up front | about 11,600 tokens |
| Titrate's router hook | 0 tokens, plus about 40 when it suggests a skill |
| Titrate's MCP tools | about 300 tokens |

## What you get

- **102 skills for many roles**, from [ai-skills-library](https://github.com/invincible2511/ai-skills-library): writing hard emails, building rubrics, diagnosing a car problem, reviewing code, planning user interviews and more. Each one asks for the facts it needs, never invents them, and says when to involve a professional.
- **Burette, the router.** It learns everyday wording from example requests. On requests it has never seen, its hints are right 86 percent of the time. [How accuracy is measured](concepts/accuracy.md).
- **Works with your tools.** A hook for Claude Code, and an MCP server for Cursor, VS Code, OpenCode, Claude Desktop, Windsurf, Gemini CLI and any other MCP client.
- **Indicator, the token meter.** `titrate doctor` shows what each way of using Titrate costs and where it is connected.
- **Local and private.** No accounts, no telemetry, nothing sent anywhere. [Privacy and your data](concepts/privacy-and-data.md).

## Quick start

```bash
titrate install      # connect the AI tools found on this machine
titrate doctor       # see token costs and what is connected
```

New here? Follow [Get started](get-started.md).

!!! note "Early release"
    Titrate is in early development and not yet published to PyPI. Until version 0.3.0 is released, install it from source as shown in [Get started](get-started.md).

## The name

Titration is the lab technique of adding a reagent drop by drop until exactly the right amount is reached. Titrate does the same with context. Its parts carry lab names too: **Burette** routes requests, **Indicator** shows token costs, **Catalyst** will be the extended memory, and **Bench** the dashboard.
