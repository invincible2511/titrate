---
title: "Tutorial: your first session with Titrate"
description: "A five minute tutorial: get a skill in Claude Code when you need it, save a decision, find it again in a new session, and see what it all costs."
---

# Your first session

In about five minutes you will get a skill at the right moment, save a decision, find it again in a new session, and see what it all costs. This tutorial uses Claude Code, where skill hints appear by themselves. With another tool, see [Connect other MCP tools](how-to/connect-mcp-tools.md).

You need Titrate installed. If `titrate --version` does not print a version, start with [Get started](get-started.md).

## 1. Connect Claude Code

If you chose **Recommended** in the setup, this is done. Otherwise:

```bash
titrate install
```

Titrate lists what it will change and asks first. Say yes. Either way, open a new Claude Code session now, because running sessions do not see the change.

## 2. Ask for something

Type this in Claude Code, as you would to a colleague:

```text
plan my week, I have too many tasks and two deadlines
```

Titrate reads the request on your computer, finds that one skill clearly fits, and adds a single line for Claude:

```text
[skills] planning-a-realistic-week: Turns a messy task list, fixed commitments and energy limits into a prioritised weekly plan with time blocks, buffers and a Friday review. Read ~/.../SKILL.md if it applies.
```

Claude opens the skill and follows it, for example by asking for your fixed commitments before it plans anything. You did not have to know that the skill exists.

Now ask something simple:

```text
what is the capital of France
```

No skill is needed, so nothing is added.

To see what Titrate would pick without using Claude, run `titrate find "your request"` in a terminal.

## 3. Save a decision

**Recommended** turned memory on. If you chose the parts yourself and left it out, turn it on:

```bash
titrate memory on
```

Open a new session and tell Claude:

```text
remember that we pin Kafka clients to 3.7, because 3.8 drops idle connections behind our proxy
```

Claude saves a note. It is a Markdown file on your computer, which you can open and edit like any other.

## 4. Find it again

Open another new session and ask:

```text
can we upgrade the kafka clients now?
```

This session has never heard of your decision, but Titrate points Claude to the note, and Claude opens it before it answers. If it does not, check what the note is called: a note is found by the words in its title, description and tags. [Use memory](how-to/use-memory.md#recall-in-claude-code) has the exact rules.

## 5. See what it costs

```bash
titrate doctor
```

It lists what every session starts with, before you type a word. The skill hints cost nothing until one fits, and memory adds about 670 tokens for its tools. Turn off whatever is not worth it to you.

## Where to go next

- [Choose skill packs](how-to/choose-packs.md) for your kind of work
- [Write your own skills and agents](how-to/write-your-own.md)
- [Work in several sessions](how-to/work-in-several-sessions.md) without two of them changing the same file
- [How Titrate works](concepts/how-it-works.md)

To remove everything again, run `titrate uninstall`. It asks before it deletes any of your data.
