---
description: "Every setting in titrate.toml, where Titrate keeps its files on Windows, macOS and Linux, and what an uninstall keeps or removes."
---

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
| `[guard]` | Rules that stop Claude Code running matching shell commands, once `titrate install --guard` has added the guard hook; see [Guard risky commands](../how-to/connect-claude-code.md#guard-risky-commands). A project's titrate.toml can add rules too. |
| `[coord]` | `enabled = true` offers the coord tools over MCP and lets the Claude Code coord hooks take part; off when left out. `titrate coord on` and `off` change it. See [Work in several sessions](../how-to/work-in-several-sessions.md). |
| `[gate]` | `enabled = true` lets the Claude Code gate hook hold heavy commands back; `titrate gate on` and `off` change it. `heavy` is how many heavy commands may run at once, from 1 to 64; left out, it follows from your processors and memory. See [Keep heavy commands from overloading your machine](../how-to/protect-your-machine.md). |
| `[ui]` | `budget` is the number of tokens per session above which the dashboard warns you; 2000 when left out. |
| `trusted_projects` | Folders whose project files Titrate uses without checking who owns them, such as `["//nas/team", "\\\\wsl.localhost\\Ubuntu\\home\\me\\work"]`; see [The project file](#the-project-file). Only this file can set it. |
| `[memory]` | Your notes, off by default; see [Memory](#memory). |
| `[ladder]` | A cheaper or local model for simple chores: `base_url`, `model` and optionally `api_key_env`, the name of the environment variable holding its key. Off when left out; see [Use the model ladder](../how-to/use-the-model-ladder.md). |

You can edit the file by hand. If it cannot be read, `titrate install` stops and says so rather than overwrite it. `titrate install` writes the whole file again, so comments in it are not kept; `titrate memory on` and `off` change only the `enabled` line, `titrate memory recall on` and `off` only the `recall` line, and `titrate coord on` and `titrate gate on` (or `off`) only the `enabled` line of their own table, keeping everything else. The [dashboard](../how-to/use-the-dashboard.md) also changes only the lines it has to.

## The project file

A `titrate.toml` at the root of a project holds a setup the team commits and shares. `titrate sync` writes and applies it; see [Share a setup with your team](../how-to/share-with-your-team.md).

```toml
# Titrate project setup, shared by everyone who works here. Apply it with: titrate sync
packs = ["software-developer", "qa-tester"]
rules = ["agents", "cursor"]

[memory]
notes = "docs/notes"
```

| Key | Meaning |
|---|---|
| `packs` | The packs Burette routes to while you work in this project. They take the place of the packs in your settings file. Leave it out to use your own choice. |
| `rules` | The instruction files that carry a short note about Titrate: `agents` (`AGENTS.md`), `cursor` (`.cursor/rules/titrate.mdc`), `gemini` (`GEMINI.md`) and `copilot` (`.github/copilot-instructions.md`). |
| `[guard]` | Rules that stop Claude Code running matching shell commands for everyone who works in this project, added to each person's own rules; see [Guard risky commands](../how-to/connect-claude-code.md#guard-risky-commands). |
| `memory.notes` | A folder inside the project, relative to its root, holding the team's [shared notes](../how-to/share-with-your-team.md#shared-notes). Everyone with memory on sees them while working in the project. A path that could lead outside the project is ignored. |

Titrate finds the file by looking in the current folder and then in each folder above it; the nearest one wins, and your own settings file never counts. The search stops at your home folder (a file there counts). It never uses a file at the root of a drive, file system or network share, or one above a mount point; a project folder that is itself a mount point, such as a container's `/workspace`, keeps its own file. A file also counts only when you own it and its folder, as described in the [security model](../concepts/security-model.md#what-titrate-enforces). Where owners cannot be confirmed, such as on a network share, a NAS, a drive that records no owner (FAT, exFAT) or a WSL folder opened from Windows, list the folder under `trusted_projects` in your settings file:

```toml
trusted_projects = ["//nas/team", "\\\\wsl.localhost\\Ubuntu\\home\\me\\work"]
```

A project file in a listed folder or below it is used whoever owns it, as git's `safe.directory` does. Each entry must be an absolute folder; a drive or file system root is ignored, and so is the setting in a project's own `titrate.toml`. `titrate sync` and `titrate doctor` name any project file they pass over, and why. `titrate sync` never writes over a `titrate.toml` in the current folder that it does not use. The Claude Code hook looks from the session's folder, and the MCP server from the folder it was started in. Unknown keys and names are ignored, and a file that cannot be read is treated as absent by the router.

## Memory

[Memory](../how-to/use-memory.md) is off by default. Its settings live in the same settings file, in a `[memory]` table and one `[memory.projects.<name>]` table per project. `titrate memory on` and `off` change `enabled` for you, and `titrate memory recall on` and `off` change `recall`; everything else is optional.

```toml
[memory]
enabled = true
# data_dir = "D:/notes/memory"        # default: a memory folder next to this file
# backup_dir = "E:/memory-backup"     # create it once, ideally on another disk

[memory.projects.global]
sources = []                          # extra folders of .md files to search, read only

[memory.projects.myapp]
match = ["github.com/me/myapp", "path:~/code/myapp"]
sources = ["~/code/myapp/docs/decisions"]
exclude = ["**/drafts/**", "**/backup-*/**"]
```

| Key under `[memory]` | Default | Meaning |
|---|---|---|
| `enabled` | `false` | Whether memory is on. |
| `recall` | `true` | Whether the Claude Code hook points to notes that clearly match a prompt, while memory is on; see [Recall in Claude Code](../how-to/use-memory.md#recall-in-claude-code). |
| `fade_days` | `180` | A note whose file has not changed for this long and that was never opened (with `memory_get` or `titrate memory read get`) ranks a little lower in search and recall, once usage has been measured that long too. It is never hidden or changed; a strong match still comes first. `0` turns fading off; see [Keeping memory useful](../how-to/use-memory.md#keeping-memory-useful). |
| `data_dir` | `memory` next to `titrate.toml` | Where `notes/` and the search index (`index.db`) live. Use a local disk: SQLite fails on network shares and is fragile on `/mnt/c` from WSL. |
| `backup_dir` | none | Where `titrate memory backup` copies every note and a snapshot of the index. It must already exist; Titrate never creates it. |
| `min_free_gb` | `5` | A note is not written below this much free space on its disk, nor a backup on the backup or index disk. |
| `warn_free_gb` | `15` | Below this, writes and `check` warn. |
| `disk_paths` | `data_dir` and `backup_dir` | Where free space is checked. |
| `snapshot_keep_days` | `30` | How long index snapshots in `backup_dir` are kept. |
| `refresh_seconds` | `30` | How often reads look for notes added or edited outside Titrate. |
| `backup_every_hours` | `24` | While `titrate mcp` runs with memory on, it looks every 5 minutes and backs up, then checks the backup, when the last one is older than this. `0` turns it off. |

| Key under `[memory.projects.<name>]` | Meaning |
|---|---|
| `match` | Which folders belong to this project: a git remote such as `github.com/me/myapp` (`*` and `?` allowed), or `path:` and a folder. A folder that matches nothing gets its own namespace from its git remote, or else from its path. Use `global` as the name for notes that apply everywhere. |
| `sources` | Extra folders (or single `.md` files) to search, read only. Each must exist. |
| `write_dir` | Where new notes for this project are saved instead of `data_dir/notes/<name>`. It must already exist. |
| `exclude` | Globs for files to leave out of the index, such as drafts and backup copies. `**/` spans folders and `*` stays within one. A glob starting with `/`, `~` or a drive letter is matched against the full path; any other glob against the path inside the source. Excluded files are still backed up. |

Paths accept `~` and environment variables. A project name with dots or slashes needs quotes: `[memory.projects."github.com/me/myapp"]`. The meaning of every key is the same as in knowledge-mcp's `config.toml`, where `[memory]` holds its top-level keys and `[memory.projects.<name>]` its `[projects.<name>]` tables.

## Where Titrate keeps its files

Every file Titrate writes belongs to one of three kinds, and upgrades and uninstalls treat each kind the same way every time.

| Kind | Files | On upgrade | On uninstall |
|---|---|---|---|
| **Your data** | `titrate.toml` | kept | kept, unless you choose to delete your settings and data |
| **Your notes** | the `memory` folder (or your `data_dir`) | kept | kept, even when you delete your settings; deleted only with `--delete-notes` or by answering yes to its own question, and never outside Titrate's folder |
| **Cache** | the router index, per-session notes and, while the dashboard runs, its address and token (`ui.json`, readable only by you on Linux and macOS), in `%LOCALAPPDATA%\titrate\Cache`, `~/Library/Caches/titrate` or `~/.cache/titrate` | rebuilt when needed | removed |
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
