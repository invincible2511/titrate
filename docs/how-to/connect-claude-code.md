# Connect Claude Code

Claude Code can use Titrate in two ways. You can use both.

| | What it does | Standing cost |
|---|---|---|
| **Router hook** | On each request, Burette suggests a skill when one clearly fits | 0 tokens, about 40 per suggestion |
| **MCP tools** | Claude can search for a skill and read it when it thinks one would help | about 300 tokens |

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

## Setting it up by hand

If you prefer, add the hook above yourself, and add the MCP server with Claude Code's own command:

```bash
claude mcp add --transport stdio --scope user titrate -- titrate mcp
```

## Remove it

```bash
titrate uninstall
```

See [Uninstall](uninstall.md).
