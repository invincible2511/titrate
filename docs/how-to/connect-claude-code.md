# Connect Claude Code

Claude Code can use Titrate in two ways. You can use both.

| | What it does | Standing cost |
|---|---|---|
| **Router hook** | On each request, Burette suggests a skill when one clearly fits, and with [memory](use-memory.md) on, points to notes that clearly match | 0 tokens, about 40 per suggestion |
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
uvx --from titrate-ai==0.6.0 titrate install --no-hook --no-mcp --packs teacher,student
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

At most two skills are suggested for a request, and each skill at most once per session (Claude Code sends a session id with every request). When nothing fits, the hook adds nothing.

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
