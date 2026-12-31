---
title: "Troubleshoot Titrate"
description: "Fix common Titrate problems: command not found, no skill hints in Claude Code, missing MCP tools, notes that are not found and commands held back."
---

# Troubleshooting

Start with this. It shows what is installed, what is connected and what is wrong with your settings:

```bash
titrate doctor
```

## The titrate command is not found

Right after installing, open a new terminal: the old one does not know the command yet. In VS Code, close and open VS Code itself.

If that does not help, the folder where uv puts commands is not on your `PATH`. Run this, then open a new terminal:

```bash
uv tool update-shell
```

If you only ever ran `uvx titrate-ai`, nothing was installed. Install it with `uv tool install titrate-ai`.

## pip says externally-managed-environment

macOS and newer Linux systems do not let `pip` install programs beside their own. Use `pipx install titrate-ai`, `uv tool install titrate-ai` or the [one-line installer](../get-started.md#1-install).

## No skill hints appear in Claude Code

1. **Open a new session.** A running session does not see a new hook.
2. **Check the connection.** `titrate doctor` should list the Claude Code hook under "Titrate connected". Inside Claude Code, `/hooks` shows it too. If it is missing, run `titrate install`.
3. **Check the request.** Run `titrate find "your request"`. If it says no skill is needed, Titrate is working and stayed quiet, because no skill clearly fits. Very short requests often end this way.
4. **Check your packs.** With [packs](choose-packs.md) chosen, only their skills are suggested. A project's `titrate.toml` can choose packs too, and doctor shows it.

Each skill gets one clear hint per session, so a second similar request gets no second one. If the wrong skill came up, or none did when one should, [report it](report-a-wrong-skill.md): it becomes a test case.

## Every hint comes twice

The Claude Code plugin and `titrate install` are both connected. Keep one. This leaves only the plugin:

```bash
titrate uninstall --keep-data
```

## The MCP tools are missing in my AI tool

1. **Restart the tool.** Most read their MCP settings only when they start. Claude Desktop has to be quit completely, not just closed.
2. **Check that the server starts.** If `titrate doctor` says the MCP server does not load, run `titrate mcp` in a terminal to see why. Installing again with `uv tool install --force titrate-ai` usually repairs it.
3. **Use the full path.** Some tools start without your `PATH`. Replace `titrate` in the entry with the path from `which titrate` (macOS, Linux) or `where titrate` (Windows).
4. **Look for an entry to paste.** Titrate does not rewrite a settings file that has comments in it. It prints the entry instead, and [Connect other MCP tools](connect-mcp-tools.md) has the shape for each tool.

## A note is not found

- `titrate memory where` shows which project a folder belongs to. A note saved in one project is not shown in another; save it as a global note if it should be.
- `titrate memory check` looks at the notes, the index and the free disk space.
- `titrate memory rebuild` makes the search index again from your notes. Your notes are not changed.

If a note exists but is never pointed to by itself, give it a title, description or tags with the words you would use when you ask.

## Memory is busy

Another program has held the notes for more than three seconds: a `titrate mcp --http` server, or a `rebuild` or `backup` that is still running. Searching still works. To save, wait for it to finish, or connect your tool to that server.

## A command was held back

That is the [gate](protect-your-machine.md), which you turned on earlier. It holds commands back while the computer is short of memory or enough heavy ones already run. `titrate gate` shows what it sees, and `titrate gate off` lets everything through again.

## The dashboard does not open or has closed

It runs only while `titrate dashboard` does. Closing the terminal ends it, and it stops by itself half an hour after its page is closed. Run `titrate dashboard` again.

## Something broke after going back to an older version

Older versions do not know the hooks of newer ones. Install the newer version again, run `titrate uninstall --keep-data`, and then install the older one.

## Start over

This removes every connection and keeps your settings and notes. Then connect again:

```bash
titrate uninstall --keep-data
titrate install
```

## Ask for help

[Open an issue](https://github.com/invincible2511/titrate/issues/new/choose) with the output of `titrate doctor`. It holds folder paths and project names, so read it before you post it.
