---
title: "Titrate compared with built-in skills and other options"
description: "When Titrate helps and when you do not need it: compared with Claude Code's built-in skills, skill collections, custom instructions and built-in memory."
---

# How it compares

Titrate is not always the right choice. This page says when it helps, when something simpler is enough, and what you give up.

## The short answer

| Your situation | What we would use |
|---|---|
| You have a handful of skills | your AI tool's own skills folder; you do not need Titrate |
| You want many skills without filling the context | Titrate |
| You use several AI tools and want the same skills and notes in all of them | Titrate |
| You want one skill, in a browser | a download from the [AI Skills Library](https://invincible2511.github.io/ai-skills-library/) |
| You need notes on your phone or in web chats | a hosted memory service; Titrate runs only on your computer |

## Skills: a list in every session, or one when it fits

| Topic | A list of every skill | Titrate |
|---|---|---|
| At the start of a session | names and descriptions of all skills | nothing in Claude Code; about 300 tokens in other tools |
| With 120 skills, listed in full | about 13,500 tokens | the same as with five |
| Who picks | the AI model, from the list | Titrate suggests, and the AI model decides |
| When it misses | a skill whose description was cut or dropped is hard to find | a hint may not come: about one in four fitting requests do not get the right one, and of short requests about two in five are not shown it |
| Setup | copy a folder | install a program |

Claude Code keeps its list short on purpose. By default it gives the list 1% of the model's context window, and when the skills do not fit, it [leaves out the descriptions](https://code.claude.com/docs/en/skills) of those you use least. That protects your context, but a skill without its description is hard for the model to choose. Titrate keeps every description searchable outside the context, so the number of skills does not matter.

A model that sees the whole list picks very well. In our test, which listed the 100 the library had then, a small model chose right for about 99% of the requests; Titrate's automatic hint finds the right one for 75%. So with few skills, a plain list is the better choice. When the AI asks Titrate itself, through the MCP tools, the right skill is among the three best candidates for 98% of the requests. [How accuracy is measured](concepts/accuracy.md) and [Token costs](concepts/tokens.md) have the tests behind these numbers.

## Custom instructions, such as CLAUDE.md

Files like `CLAUDE.md` and `AGENTS.md` are read in every session, so they suit short rules that always apply, such as "use tabs" or "run the tests before you commit". They are a poor place for a method you need once a week. Use both: keep the rules there and the methods in skills.

## Memory: built in, hosted, or Titrate's

| Topic | Claude Code's own memory | A hosted memory service | Titrate's memory |
|---|---|---|---|
| Where notes are | Markdown files on your computer | on a server | Markdown files on your computer |
| Which tools can use them | Claude Code | those the service connects to, often phones and web chats too | any MCP tool on your computer |
| What each session loads | the start of its index file, up to 200 lines or 25 KB | differs | about 670 tokens for the tools; a note only when it fits |
| Account | none beyond Claude Code | usually | none |
| Finds notes by | the index the model reads | often by meaning | words, not meaning |

Claude Code's memory needs no setup and is enough for many people. Titrate's helps when notes should reach more than one AI tool, or when there are more than fit in one index file. It searches by words: a note about "Kafka clients" is not found by asking about "message queue libraries". Services that search by meaning do better there.

## What you give up with Titrate

- One more program to install and update.
- Automatic hints work in Claude Code only.
- It works on the computer where it is installed, not in web chats or on a phone.

Is something here wrong or out of date? [Tell us](https://github.com/invincible2511/titrate/issues/new/choose). We checked the facts about Claude Code against its documentation in December 2026.
