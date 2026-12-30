---
title: "Add skills to Claude Code"
description: "Add 129 tested skills to Claude Code with a router hook, MCP tools or a plugin. The hook costs 0 tokens until a skill clearly fits your request."
---

# Connect Claude Code

Claude Code can use Titrate in two ways. You can use both.

| | What it does | Standing cost |
|---|---|---|
| **Router hook** | On each request, Burette suggests a skill when one clearly fits, and with [memory](use-memory.md) on, points to notes that clearly match | 0 tokens, about 90 per suggestion |
| **MCP tools** | Claude can search for a skill and read it when it thinks one would help | about 300 tokens |

## As a Claude Code plugin

The plugin needs [uv](https://docs.astral.sh/uv/). Run this inside Claude Code:

```text
/plugin install titrate --marketplace invincible2511/titrate
```

or this in a terminal:

```bash
claude plugin install titrate --marketplace invincible2511/titrate
```

The plugin adds both the router hook and the MCP tools, and nothing else: no skills are loaded up front. It runs a released `titrate-ai` package through `uvx`, which downloads it once, when the next Claude Code session starts. Without uv, every request shows a hook error and `/mcp` lists the server as failed; use `titrate install` below instead.

To limit suggestions to some [skill packs](choose-packs.md), run this once in a terminal:

```bash
uvx --from titrate-ai==0.11.0 titrate install --no-hook --no-mcp --packs teacher,student
```

Use the plugin or `titrate install`, not both: with both, every hint and both MCP tools come twice, and `titrate doctor` says so. If you used `titrate install` before, run `titrate uninstall --keep-data` first. Remove the plugin with `/plugin uninstall titrate@titrate`.

## Automatic setup

```bash
titrate install
```

This adds both, if Claude Code is installed. To add only one:

```bash
titrate install --no-mcp    # router hook only
titrate install --no-hook   # MCP tools only
```

Start a new Claude Code session afterwards so both changes are loaded. Check with `/hooks` and `/mcp` inside Claude Code, or run `titrate doctor`.

## What the hook looks like

Titrate adds this to `~/.claude/settings.json` (or the folder in `CLAUDE_CONFIG_DIR`), keeping everything else in the file:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {
        "hooks": [
          { "type": "command", "command": "/full/path/to/titrate", "args": ["hook", "claude-code"], "timeout": 10 }
        ]
      }
    ]
  }
}
```

The command runs directly, without a shell, which avoids quoting problems on Windows. When a request clearly needs a skill, Claude sees one short line such as:

```text
[skills] drafting-difficult-emails: Drafts a hard email ... Read /full/path/SKILL.md if it applies.
```

A clear hint names at most two skills, each once per session (Claude Code sends a session id with every request). A short request with no clear match can get up to three possible skills instead; one of those can still come as a clear hint later. When nothing fits, the hook adds nothing.

With [memory](use-memory.md) on, the same hook also points to up to three of your notes that clearly match the request, each at most once per session; see [Recall in Claude Code](use-memory.md#recall-in-claude-code). `titrate memory recall off` stops that and keeps the skill suggestions.

## Keep what matters when a session is compacted

When a long session fills its context, Claude Code compacts it into a summary, and details such as your decisions or the next step can get lost. Titrate can add a compaction hook that tells the summary what to keep: every decision and constraint you gave (quoted), open questions, the current task and next step, files changed, background jobs, test and review results, and why each choice was made. It also adds the folder and git branch.

```bash
titrate install --compact
```

The guided setup offers it too. It costs nothing until a session is compacted, then about 200 tokens for that compaction, which `titrate doctor` shows. It never stops a compaction, even if something goes wrong. It adds this beside the router hook:

```json
"PreCompact": [
  { "hooks": [ { "type": "command", "command": "/full/path/to/titrate", "args": ["hook", "claude-code", "precompact"], "timeout": 10 } ] }
]
```

`titrate uninstall` removes it with everything else; running `titrate install` again without `--compact` keeps it. If you go back to Titrate 0.6 or earlier, run `titrate uninstall` first: older versions do not know this hook and would stop compactions.

## Guard risky commands

The guard stops Claude Code running a shell command that matches one of your rules, such as a deploy to production or a force-push, and tells Claude why so it can ask you instead. Write the rules in the `[guard]` table of your [settings](../reference/configuration.md), then add the hook:

```toml
[guard]
terraform-in-prod = ["terraform apply", "prod"]
no-force-push = ["git push", "--force"]
no-root-delete = "rm -rf /"
```

```bash
titrate install --guard
```

Each key names a rule. Its value is a phrase, or a list of phrases that must all appear in the command for the rule to stop it. Matching ignores upper and lower case and extra spaces, and a phrase matches anywhere, even inside a longer word: `--force` also stops `--force-with-lease`, and `prod` also matches `product`. Each phrase needs at least three characters. A project's `titrate.toml` can add rules in its own `[guard]` table, for everyone who works on it; they add to yours and never remove them, and Claude is told which file a rule came from. `titrate doctor` lists the rules in use and any it had to ignore.

The guard checks commands Claude runs with its Bash and PowerShell tools, and lets a command through whenever it cannot decide, for example when a project file is broken. It is a safety net for mistakes, not a security boundary: a command can always be written in a way a phrase does not catch. It adds no tokens unless it stops a command. If you go back to Titrate 0.6 or earlier, run `titrate uninstall` first: older versions do not know this hook and would stop every shell command.

## Work in several sessions

`titrate install --coord` lets Claude Code sessions in one project see each other, claim the files they edit and leave messages. It costs no tokens while you run one session, unless another one left it a handoff note. See [Work in several sessions](work-in-several-sessions.md). If you go back to Titrate 0.6 or earlier, run `titrate uninstall` first.

## Keep heavy commands in check

`titrate install --gate` holds a heavy command back while this machine is short of memory or already busy with others. See [Keep heavy commands from overloading your machine](protect-your-machine.md). If you go back to Titrate 0.6 or earlier, run `titrate uninstall` first.

## Setting it up by hand

If you prefer, add the router hook from [What the hook looks like](#what-the-hook-looks-like) yourself, and add the MCP server with Claude Code's own command:

```bash
claude mcp add --transport stdio --scope user titrate -- titrate mcp
```

## Remove it

```bash
titrate uninstall
```

See [Uninstall](uninstall.md).
