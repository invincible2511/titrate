---
description: "Create your own AI skill or agent from a template with titrate new. Your files sit in a folder that updates never touch and uninstall never deletes."
---

# Write your own skills and agents

Titrate can use skills and agents you write yourself, next to the ones it ships. They live in a folder of your own that updates never touch and uninstall never deletes.

## A skill

```bash
titrate new skill writing-release-notes "Writes release notes from a list of merged changes. Use when asked for release notes or a changelog entry."
```

This creates two files in the `mine/skills/writing-release-notes/` folder next to your [settings](../reference/configuration.md):

- `SKILL.md`, with your description and the usual sections (when to use it, inputs, steps, output, an example, limits). Fill in the steps: they are what the AI follows.
- `triggers.yml`, for a few requests that should pick the skill, in the words people actually type. Burette, Titrate's router, learns from them, so a handful of varied ones make a real difference.

Your skills count in every pack choice. Burette suggests them in Claude Code, and `find_skill` and `get_skill` find them for any MCP tool, as soon as you save the files. Check how a request routes:

```bash
titrate route "write the release notes for these merged changes"
```

The description matters most: say what the skill does and when to use it, with the words someone would type when they need it. If a library skill already has the same name, the library's stays and `titrate doctor` says yours is not used.

## An agent

```bash
titrate new agent release-checker "Checks a release before tagging: versions, notes and tags agree. Returns a pass or a list of problems."
titrate install --no-hook --no-mcp --agents release-checker
```

The first command creates `mine/agents/release-checker.md`, with your description, the tools it may use and its sections. Fill in how it works and what it returns, and give it only the tools it needs: `read`, `search`, `edit`, `shell`, `web` or `mcp`. The second command adds it to Claude Code and OpenCode in their own formats, like the [library's agents](use-agents.md); `titrate install --agents` with no names adds yours along with all of those.

## When something is not picked up

`titrate doctor` lists any of your files it leaves out, and why: a name that does not match its folder or file name, a missing description, a file it cannot read, or a name the library already uses.

## Sharing them

They are plain Markdown files. To share one, copy its folder or file, or contribute it to [ai-skills-library](https://github.com/invincible2511/ai-skills-library/blob/main/CONTRIBUTING.md) so everyone gets it, tested.
