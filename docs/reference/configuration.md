# Settings and files

## The settings file

`titrate install` saves your choices in `titrate.toml`:

| System | Location |
|---|---|
| Windows | `%APPDATA%\titrate\titrate.toml` |
| macOS | `~/Library/Application Support/titrate/titrate.toml` |
| Linux | `~/.config/titrate/titrate.toml` (or `$XDG_CONFIG_HOME/titrate`) |

```toml
# Titrate settings. Read by the router hook and the MCP server.

packs = ["teacher", "student"]
hook = true
mcp = true
```

| Key | Meaning |
|---|---|
| `packs` | The packs Burette routes to. Leave it out to use every skill. Names come from `titrate list`. |
| `hook` | Whether the Claude Code router hook was chosen at install. |
| `mcp` | Whether MCP server entries were chosen at install. |

You can edit the file by hand. If it cannot be read, `titrate install` stops and says so rather than overwrite it.

## Where Titrate keeps its files

Every file Titrate writes belongs to one of three kinds, and upgrades and uninstalls treat each kind the same way every time.

| Kind | Files | On upgrade | On uninstall |
|---|---|---|---|
| **Your data** | `titrate.toml` | kept | kept, unless you choose to delete everything |
| **Cache** | the router index and per-session notes, in `%LOCALAPPDATA%\titrate\Cache`, `~/Library/Caches/titrate` or `~/.cache/titrate` | rebuilt when needed | removed |
| **Integrations** | the hook and MCP entries in your AI tools' settings, the record of them (`installed.json`) and backups of every file changed (`backups/`), next to `titrate.toml` | updated in place | removed, keeping any edits you made since |

## Settings Titrate changes in other tools

| Tool | File | What is added |
|---|---|---|
| Claude Code | `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR`) | one `UserPromptSubmit` hook |
| Claude Code | through `claude mcp add --scope user` | a `titrate` MCP server |
| Claude Desktop | `claude_desktop_config.json` | a `titrate` entry under `mcpServers` |
| Cursor | `~/.cursor/mcp.json` | a `titrate` entry under `mcpServers` |
| VS Code (GitHub Copilot) | `~/.copilot/mcp-config.json` | a `titrate` entry under `mcpServers` |
| OpenCode | `~/.config/opencode/opencode.json` | a `titrate` entry under `mcp.servers` |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` | a `titrate` entry under `mcpServers` |
| Gemini CLI | `~/.gemini/settings.json` | a `titrate` entry under `mcpServers` |
| Codex | through `codex mcp add`, in `~/.codex/config.toml` (or `$CODEX_HOME`) | a `[mcp_servers.titrate]` table |

Titrate only changes a file for a tool that is installed, backs it up first, and leaves alone any file with comments and any existing entry named `titrate` that it did not write. For Claude Code's MCP server and for Codex, it uses the tool's own `mcp add` and `mcp remove` commands instead of editing the file.
