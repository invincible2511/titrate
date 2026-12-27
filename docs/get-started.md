---
title: "Install Titrate and get started"
description: "Install Titrate on Windows, macOS, Linux or WSL in about five minutes, connect it to Claude Code or another AI tool, and watch it pick a skill."
---

# Get started

This takes about five minutes: install Titrate, connect it to your AI tools, and watch it pick a skill.

## 1. Install

=== "One line (nothing installed yet)"

    Installs [uv](https://docs.astral.sh/uv/) if needed, then Titrate, then starts the guided setup:

    ```bash
    # macOS, Linux, WSL
    curl -LsSf https://raw.githubusercontent.com/invincible2511/titrate/main/install.sh | sh
    ```

    ```powershell
    # Windows
    powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/invincible2511/titrate/main/install.ps1 | iex"
    ```

    Both scripts are short; read them first if you like: [install.sh](https://github.com/invincible2511/titrate/blob/main/install.sh), [install.ps1](https://github.com/invincible2511/titrate/blob/main/install.ps1).

=== "uv"

    ```bash
    uv tool install "titrate-ai[mcp]"
    ```

=== "pip"

    Needs Python 3.11 or newer.

    ```bash
    pip install "titrate-ai[mcp]"
    ```

=== "From source"

    For contributors:

    ```bash
    git clone --recurse-submodules https://github.com/invincible2511/titrate.git
    uv tool install "./titrate[mcp]"
    ```

    `--recurse-submodules` matters: the skills come from a submodule, and without it the install has none.

The `[mcp]` extra adds the MCP server used by Cursor, VS Code, OpenCode and other tools. Leave it out if you only use the Claude Code hook.

Check it works:

```bash
titrate --version
titrate list --role teacher
```

!!! tip
    `uv tool install` gives you a lasting `titrate` command. Hooks and MCP servers call that command, so a one-off `uvx` run is not enough to connect your tools.

## 2. Try the router

Ask Burette which skill a request needs. Nothing is sent anywhere; it runs on your machine.

```bash
titrate route "I need to write a firm but polite email to my landlord about the broken heating"
```

```text
drafting-difficult-emails  (15.81)
  Drafts a hard email, such as saying no, chasing a late reply, apologising, raising a problem or delivering bad news, in two tone variants with subject lines.
  ~/.../skills/general/drafting-difficult-emails/SKILL.md
```

A request that needs no skill gets no suggestion:

```bash
titrate route "what is the capital of France"
```

```text
No skill needed for this request.
```

## 3. Connect your AI tools

The easiest way is the guided setup. In a terminal, run `titrate` on its own (or `titrate setup`). `uvx titrate-ai` starts the same setup without installing anything first, and offers to install the `titrate` command your tools will call.

```text
Titrate: exactly enough context for your AI tools.

AI tools found: Claude Code, Cursor

? Which skills should Titrate offer?  (space to tick, enter to go on)
 > [x] All skills
   [ ] Teacher (5)
   [ ] Software developer (5)
   ...
? How should Titrate connect?
 > [x] Automatic hints in Claude Code (router hook, 0 tokens until a skill fits)
   [x] MCP server for your MCP tools (about 292 tokens per session)
```

It shows what it will change and asks before going ahead. Nothing is changed until you say yes.

### Without questions

For scripts, or if you prefer flags, see what would change first:

```bash
titrate install --dry-run
```

Then connect:

```bash
titrate install
```

It lists what it will change and asks before going ahead (`--yes` skips the question). Titrate adds a hook to Claude Code and an MCP server entry to each other supported tool it finds. It backs up every settings file before changing it and records each change, so [uninstall](how-to/uninstall.md) can undo exactly what it did.

## 4. Check the result

```bash
titrate doctor
```

It shows the token cost of each way of using Titrate, the AI tools it found, and where Titrate is now connected.

## Next steps

- [Your first session](tutorial.md): a five minute tutorial
- [Connect Claude Code](how-to/connect-claude-code.md) in detail
- [Connect Cursor, VS Code, OpenCode and other MCP tools](how-to/connect-mcp-tools.md)
- [Route only the skills for your work](how-to/choose-packs.md)
- [Troubleshooting](how-to/troubleshooting.md), if something does not work
