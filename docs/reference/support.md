---
description: "Which AI tools and install methods work with Titrate: Claude Code, Claude Desktop, Codex, Cursor, VS Code, OpenCode, Windsurf and Gemini CLI."
---

# Supported tools and installs

What works where, as tested in this release. Anything not listed here is not supported yet.

## AI tools

| Tool | Router hook (automatic hints) | MCP tools (`find_skill`, `get_skill`) | Set up by |
|---|---|---|---|
| Claude Code | yes | yes | `titrate install`, or the [plugin](../how-to/connect-claude-code.md#as-a-claude-code-plugin) |
| Claude Desktop | no | yes | `titrate install` |
| Codex | no | yes | `titrate install` (through `codex mcp add`) |
| Cursor | no | yes | `titrate install` |
| VS Code (GitHub Copilot) | no | yes | `titrate install`; the [Titrate extension](https://marketplace.visualstudio.com/items?itemName=invincible2511.titrate) adds a panel with your AI sessions |
| OpenCode | no | yes | `titrate install` |
| Windsurf | no | yes | `titrate install` |
| Gemini CLI | no | yes | `titrate install` |

Only Claude Code lets a tool add context before each request, so automatic hints are Claude Code only. Every other tool uses the MCP tools, which cost about 300 tokens of standing context. Any other MCP client can use them too: see [Connect other MCP tools](../how-to/connect-mcp-tools.md).

## Ways to install

| Way | Needs | Status |
|---|---|---|
| One-line installer (`install.sh`, `install.ps1`) | nothing; installs uv if needed | available |
| `uv tool install titrate-ai`, `pipx install titrate-ai`, or `pip install titrate-ai` in a virtual environment | uv, or Python 3.11+ | available |
| `uvx titrate-ai` (no install) | uv | available |
| Claude Code plugin | Claude Code and uv | available |
| `npx titrate-ai` | Node.js and uv | available |
| `brew install invincible2511/titrate/titrate` | Homebrew (macOS, Linux) | available |
| `scoop bucket add titrate https://github.com/invincible2511/scoop-titrate` then `scoop install titrate` | Scoop (Windows) | available |
| winget | | not planned yet: it needs a signed Windows installer |

Every way runs the same `titrate-ai` package from PyPI, so the skills, router and accuracy are the same everywhere.

## Systems

Tests run on Linux and Windows for every change, and on macOS weekly and for every release. Python 3.11 or later.
