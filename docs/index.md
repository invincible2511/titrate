---
title: "AI skills for Claude Code and MCP, only when needed"
description: "Free, local tool that gives Claude Code, Cursor, VS Code and any MCP client 120 tested skills, loaded only when a task needs them, so your context stays small."
---

# Titrate

## How it works

Most skill collections hand your AI tool a list of every skill at the start of every session. With 120 skills, listed in full, that is about 13,500 tokens before you type a word. Some tools shorten the list to save room, and then the skills they cut are hard to find.

Titrate keeps that list out of the context. Its router, Burette, reads each request on your computer and names a skill only when one clearly fits. On 343 requests kept aside for testing, 96.7% of its hints named the right skill; on a harder set it is about nine in ten. [How accuracy is measured](concepts/accuracy.md)

See it [in one picture](concepts/how-it-works.md), or read [when you do not need Titrate](comparison.md).

## What you get

- **120 skills for many roles**, from the [AI Skills Library](https://invincible2511.github.io/ai-skills-library/): writing hard emails, building rubrics, diagnosing a car problem, reviewing code, planning user interviews and more. Each one asks for the facts it needs, never invents them, and says when to involve a professional.
- **It works with your tools.** A hook for Claude Code, and an MCP server for Cursor, VS Code, OpenCode, Claude Desktop, Windsurf, Gemini CLI, Codex and any other MCP client.
- **You can see what it costs.** `titrate doctor` shows the tokens each way of using Titrate takes and where it is connected.
- **It stays on your computer.** No account, no telemetry, nothing sent anywhere. [Privacy and your data](concepts/privacy-and-data.md)

## Quick start

```bash
uv tool install "titrate-ai[mcp]"    # or: pip install "titrate-ai[mcp]"
titrate                              # guided setup: pick skills, connect your AI tools
titrate doctor                       # see token costs and what is connected
```

No Python or uv yet? [Get started](get-started.md) has a one-line installer for each system. Then try the [five minute tutorial](tutorial.md), or look through the [questions](faq.md).

## The name

Titration is the lab technique of adding a reagent drop by drop until exactly the right amount is reached. Titrate does the same with context. Its parts carry lab names too: **Burette** routes requests, **Indicator** shows token costs, **Catalyst** will be the extended memory, and **Bench** the dashboard.
