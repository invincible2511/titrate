---
title: "Add skills to Cursor, VS Code, Codex and other MCP tools"
description: "Add AI skills to Cursor, VS Code, OpenCode, Claude Desktop, Windsurf, Gemini CLI, Codex or any MCP client for about 300 tokens a session."
---

# Connect other MCP tools

Any tool that supports MCP (the Model Context Protocol) can use Titrate's two tools, `find_skill` and `get_skill`. Together they cost about 300 tokens of context per session, and a skill's text is only added when the AI asks for it.

With [memory](use-memory.md) on, the same server also offers five memory tools, so your notes come along with no extra setup.

## Automatic setup

```bash
titrate install
```

Titrate adds a `titrate` server entry for each supported tool it finds on your machine. It never creates settings for tools you do not have. It never rewrites a settings file that has comments in it, or a `titrate` entry it did not write; for a file with comments it prints the exact entry to paste instead.

MCP entries need the optional MCP extra. If Titrate was installed without it, `titrate install` skips them and says so.

## Settings for each tool

If you set things up by hand, or `titrate install` asked you to paste an entry, use the shape for your tool. Replace `titrate` with the full path from `which titrate` (macOS, Linux) or `where titrate` (Windows) if the tool cannot find the command.

=== "Cursor"

    File: `~/.cursor/mcp.json`

    ```json
    { "mcpServers": { "titrate": { "command": "titrate", "args": ["mcp"] } } }
    ```

=== "VS Code (GitHub Copilot)"

    File: `~/.copilot/mcp-config.json` (or the folder in `COPILOT_HOME`), the per-user file VS Code's documentation recommends for new setups. If you use VS Code's older editor-managed `mcp.json` (opened with **MCP: Open User Configuration**), add the server there under `servers` with the same fields.

    ```json
    { "mcpServers": { "titrate": { "type": "stdio", "command": "titrate", "args": ["mcp"], "tools": ["*"] } } }
    ```

=== "OpenCode"

    File: `~/.config/opencode/opencode.json`

    ```json
    { "mcp": { "servers": { "titrate": { "type": "local", "command": ["titrate", "mcp"] } } } }
    ```

    If you use `opencode.jsonc`, Titrate leaves it alone; add the entry yourself.

=== "Claude Desktop"

    File: `claude_desktop_config.json` in Claude's settings folder (`%APPDATA%\Claude` on Windows, `~/Library/Application Support/Claude` on macOS)

    ```json
    { "mcpServers": { "titrate": { "command": "titrate", "args": ["mcp"] } } }
    ```

=== "Windsurf"

    File: `~/.codeium/windsurf/mcp_config.json`

    ```json
    { "mcpServers": { "titrate": { "command": "titrate", "args": ["mcp"] } } }
    ```

=== "Gemini CLI"

    File: `~/.gemini/settings.json`

    ```json
    { "mcpServers": { "titrate": { "command": "titrate", "args": ["mcp"] } } }
    ```

=== "Codex"

    File: `~/.codex/config.toml` (or the folder in `CODEX_HOME`). `titrate install` adds the entry with Codex's own command rather than editing the file, and so can you:

    ```bash
    codex mcp add titrate -- titrate mcp
    ```

    It writes this table:

    ```toml
    [mcp_servers.titrate]
    command = "titrate"
    args = ["mcp"]
    ```

=== "Any other MCP client"

    Run `titrate mcp` as a stdio server. Most clients take a `command` of `titrate` and `args` of `["mcp"]`.

    A client that only speaks HTTP can use `titrate mcp --http` at `http://127.0.0.1:8766/mcp`; see [Share one server between Windows and WSL](use-memory.md#share-one-server-between-windows-and-wsl).

## Check it

```bash
titrate doctor
```

The "Titrate connected" section lists every tool above where it finds a `titrate` server entry in the files `titrate install` writes to. `doctor` may also list tools Titrate cannot connect automatically yet; for those, use the "Any other MCP client" settings.
