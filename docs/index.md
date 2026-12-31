---
title: "AI skills, memory and teamwork for Claude Code and MCP tools"
description: "The free, open source toolkit that finds the right skill, remembers your decisions and coordinates sessions in Claude Code, Cursor and any MCP tool."
---

# Titrate

## How it works

Most skill collections hand your AI tool a list of every skill at the start of every session. With 129 skills, listed in full, that is about 14,400 tokens before you type a word. Some tools shorten the list to save room, and then the skills they cut are hard to find.

Titrate keeps that list out of the context. Its router, Burette, reads each request on your computer and names a skill only when one clearly fits. On 388 requests kept aside for testing, 97.9% of its hints named the right skill; on a harder set it is about nine in ten. [How accuracy is measured](concepts/accuracy.md)

See it [in one picture](concepts/how-it-works.md), or read [when you do not need Titrate](comparison.md).

## What you get

- **129 skills for many roles**, from the [AI Skills Library](https://invincible2511.github.io/ai-skills-library/): writing hard emails, building rubrics, diagnosing a car problem, reviewing code, planning user interviews and more. Each one asks for the facts it needs, never invents them, and says when to involve a professional.
- **Your own skills**, found like the others. [Write your own](how-to/write-your-own.md)
- **21 specialist agents** for Claude Code and OpenCode, such as a code reviewer and a debugger, each working in its own context. [Use agents](how-to/use-agents.md)
- **Memory.** Your decisions stay as Markdown notes on your computer. Claude Code is pointed to a note when it fits, and any MCP tool can search them. [Use memory](how-to/use-memory.md)
- **Teamwork.** AI sessions in one project see each other, claim files, leave messages and hand work over. A session is warned when another one holds a file. [Work in several sessions](how-to/work-in-several-sessions.md)
- **Protection.** When several sessions run builds and tests at once, a gate holds commands back while your computer is nearly out of memory. [Keep heavy commands in check](how-to/protect-your-machine.md). In Claude Code, a guard also stops commands that match [your own rules](how-to/connect-claude-code.md#guard-risky-commands).
- **A cheaper model for simple chores**, hosted or local, so your main model does not have to read every file. [Use the model ladder](how-to/use-the-model-ladder.md)
- **A dashboard** of your sessions, skills, notes and settings in one window. [Use the dashboard](how-to/use-the-dashboard.md)
- **It works with your tools.** A hook for Claude Code, and an MCP server for Cursor, VS Code, OpenCode, Claude Desktop, Windsurf, Gemini CLI, Codex and any other MCP client.
- **You can see what it costs.** `titrate doctor` shows the tokens each way of using Titrate takes and where it is connected.
- **It stays on your computer.** No account and no telemetry. Titrate sends nothing anywhere, unless you set up the optional [model ladder](how-to/use-the-model-ladder.md). [Privacy and your data](concepts/privacy-and-data.md)

The skills work as soon as you connect a tool. **Recommended** in the setup also switches on memory, teamwork and protection. You can switch every part on or off later, and the dashboard shows what each one costs in tokens.

## Quick start

```bash
uv tool install titrate-ai    # or: pipx install titrate-ai
titrate                       # guided setup: pick skills, connect your AI tools
titrate doctor                # see token costs and what is connected
```

No Python or uv yet? [Get started](get-started.md) has a one-line installer for each system. Then try the [five minute tutorial](tutorial.md), or look through the [questions](faq.md).

## The name

Titration is the lab technique of adding a reagent drop by drop until exactly the right amount is reached. Titrate does the same with context. Its parts carry lab names too: **Burette** routes requests, **Indicator** shows token costs, and **Bench** is the dashboard.
