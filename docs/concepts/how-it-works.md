---
title: "How Titrate works: skills on demand for AI tools"
description: "How a request becomes a skill hint in Titrate: matched on your computer, one short line when a skill fits, and nothing added when none does."
---

# How Titrate works

An AI tool can only use what is in its context, and everything in its context costs tokens and attention. Titrate keeps skills and notes outside the context, and brings one in when your request needs it.

![A request goes to Titrate on your computer. If a skill clearly fits, one line of about 90 tokens is added and the AI opens the skill. If nothing fits, nothing is added.](../assets/how-it-works.svg)

## From request to skill

1. **You type a request.** Before Claude Code sends it, it runs Titrate's hook.
2. **Titrate compares it with every skill.** This takes a fraction of a second, uses no AI model and sends nothing anywhere. [How Burette picks a skill](how-burette-works.md) explains the matching.
3. **One line is added, or none.** For a clear match, the line holds the skill's name, what it does and where it is. When no skill stands out, it may name up to three possible ones instead.
4. **The AI decides.** It opens the skill if it applies, and only then is the full text read: about 1,900 tokens for a typical skill.

Each skill gets one clear hint per session at most.

## In tools other than Claude Code

Other tools do not let a program add a line before each request. There, Titrate offers two small MCP tools instead: one finds a skill, the other reads it. The AI calls them when it thinks a skill could help. They cost about 300 tokens per session, however many skills there are.

## What else can be switched on

Everything below is off until you turn it on, and `titrate doctor` shows what each one costs.

| Part | What it does |
|---|---|
| [Memory](../how-to/use-memory.md) | keeps your decisions as Markdown notes, and points to one when it fits |
| [Agents](../how-to/use-agents.md) | gives a big task to a specialist that works in its own context |
| [Coord](../how-to/work-in-several-sessions.md) | lets sessions in one project see each other and claim files |
| [Gate](../how-to/protect-your-machine.md) | holds heavy commands back while the computer is short of memory |
| [Model ladder](../how-to/use-the-model-ladder.md) | hands simple chores to a cheaper model |

## Where everything lives

- **The skills** come inside the installed package, so they work offline and match the version you have.
- **Your settings, notes and own skills** are plain files in one folder. Updates never touch them.
- **The entries in your AI tools' settings** are recorded when they are added, so `titrate uninstall` can take out exactly those.

[Settings and files](../reference/configuration.md) lists every path.

## What it does not do

- It does not make the model better. A skill gives the model a method, checks and limits for one kind of task.
- It does not always speak up. It would rather stay quiet than suggest the wrong skill: on our test requests, about one in four that had a fitting skill did not get the right hint, and short requests are harder. [How accuracy is measured](accuracy.md) has the numbers.
- It does not change what you type or what the AI answers.
