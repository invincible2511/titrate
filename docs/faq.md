---
title: "Titrate: frequently asked questions"
description: "Short answers about Titrate: price, privacy, supported AI tools, token costs, how it differs from built-in skills, and how to remove it."
---

# Questions

## Is it free?

Yes. The code is open source under the MIT licence, there is no paid version and no account. You still pay your AI provider for what your AI tool uses.

## Does it send my requests or files anywhere?

No. Titrate has no server, no telemetry and no account, and it picks skills on your computer without an AI model. When your AI tool opens a skill or a note, that text becomes part of your conversation and goes to your AI provider, like anything else in it. The optional [model ladder](how-to/use-the-model-ladder.md) sends files to the model you choose, and is off until you set one up. See [Privacy and your data](concepts/privacy-and-data.md).

## Which AI tools does it work with?

Claude Code, Claude Desktop, Codex, Cursor, VS Code with GitHub Copilot, OpenCode, Windsurf, Gemini CLI, and any other tool that supports MCP. Hints that appear by themselves work in Claude Code only. [Supported tools](reference/support.md) has the details.

## Does it work in ChatGPT or on claude.ai?

Titrate runs on your computer, and those websites cannot reach it. You can still use the skills there: the [AI Skills Library](https://invincible2511.github.io/ai-skills-library/) has a download for Claude and a prompt to copy for any other assistant.

## Do I need Python?

Only if you install with pip. The one-line installer and uv bring what they need.

## Do I have to know the skills by name?

No. Ask in your own words, and Titrate finds the skill. To look around anyway, run `titrate list` or browse the [library](https://invincible2511.github.io/ai-skills-library/).

## Is it only for programmers?

No. There are skills for teachers, job seekers, small business owners, mechanics, managers and more. Connecting it takes one command in a terminal, and the library needs only a browser.

## How is it different from the skills built into my AI tool?

The skills are the same kind of file. The difference is how one is found. Your tool puts a list of all its skills into every session; Titrate keeps the list outside and names one when it fits. With five skills that hardly matters. With a hundred it does. See [How it compares](comparison.md).

## I only want the memory. Do I need all of Titrate?

No. Install [Titrate Second Brain](https://invincible2511.github.io/titrate-second-brain/) on its own: the same notes, search and pointers, without the skills and the rest. Titrate uses that very package.

## Will it slow my AI tool down?

A little. In Claude Code, the check before each message takes 0.4 to 1.6 seconds on a Windows laptop, depending on how busy it is, and 0.1 to 0.5 on Linux in WSL. With memory on it takes longer. Nearly all of that is Python starting; the matching takes about a millisecond. Other tools ask Titrate only when they need it.

## Can I add my own skills?

Yes. `titrate new skill` makes one from a template, and it is found like the others. See [Write your own skills and agents](how-to/write-your-own.md).

## Can I trust the skills?

Each one is a text file you can read. An automatic check looks for hidden characters and risky commands before a skill is published. The skills help you do a job; they do not replace a doctor, lawyer or electrician, and they say when you need one. See the [professional disclaimer](project/disclaimer.md).

## How do I update it?

`uv tool upgrade titrate-ai`. If you installed it with pip, Homebrew or Scoop, use that tool's own upgrade command. Your settings, notes and own skills stay. See [what is new](project/changelog.md).

## How do I remove it?

Run `titrate uninstall`. It takes out what it added to your AI tools, and asks before deleting any of your data. See [Uninstall](how-to/uninstall.md).
