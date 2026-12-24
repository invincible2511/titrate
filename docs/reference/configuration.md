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

## The project file

A `titrate.toml` at the root of a project holds a setup the team commits and shares. `titrate sync` writes and applies it; see [Share a setup with your team](../how-to/share-with-your-team.md).

```toml
# Titrate project setup, shared by everyone who works here. Apply it with: titrate sync
packs = ["software-developer", "qa-tester"]
rules = ["agents", "cursor"]
```

| Key | Meaning |
|---|---|
| `packs` | The packs Burette routes to while you work in this project. They take the place of the packs in your settings file. Leave it out to use your own choice. |
| `rules` | The instruction files that carry a short note about Titrate: `agents` (`AGENTS.md`), `cursor` (`.cursor/rules/titrate.mdc`), `gemini` (`GEMINI.md`) and `copilot` (`.github/copilot-instructions.md`). |

Titrate finds the file by looking in the current folder and then in each folder above it; the nearest one wins, and your own settings file never counts. The Claude Code hook looks from the session's folder, and the MCP server from the folder it was started in. Unknown keys and names are ignored, and a file that cannot be read is treated as absent by the router.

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
