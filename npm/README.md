# titrate-ai

**Exactly enough context.** Titrate gives your AI tools 100 tested skills that load only when a task needs them, so every session stays lean.

- **Automatic hints** in Claude Code, and `find_skill` and `get_skill` MCP tools for Claude Desktop, Codex, Cursor, VS Code, OpenCode, Windsurf and Gemini CLI.
- **Memory, if you want it**: notes as plain Markdown files on your machine, which your AI tools can find.
- **Safe setup**: changes only the tools you have, backs up every settings file it edits, and `titrate uninstall` removes exactly what it added.
- **Private**: no account, no telemetry, nothing leaves your machine.

## Use

You need Node.js 18 or later and [uv](https://docs.astral.sh/uv/).

```bash
npx titrate-ai                                    # guided setup
npx titrate-ai doctor                             # token costs and what is connected
npx titrate-ai route "plan my week"               # which skill a request would load
```

This package is a small launcher. It runs the [titrate-ai](https://pypi.org/project/titrate-ai/) Python package of the same version through uv, and is published from GitHub with provenance. To install the `titrate` command itself, use `uv tool install "titrate-ai[mcp]"`, Homebrew or Scoop: see [Install](https://invincible2511.github.io/titrate/get-started/).

## Links

- Guide: [invincible2511.github.io/titrate](https://invincible2511.github.io/titrate/)
- Source and issues: [github.com/invincible2511/titrate](https://github.com/invincible2511/titrate)
- Licence: MIT
