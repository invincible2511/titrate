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
    uv tool install titrate-ai
    ```

=== "pipx or pip"

    Needs Python 3.11 or newer.

    ```bash
    pipx install titrate-ai    # keeps Titrate apart from your other Python programs
    pip install titrate-ai     # inside a virtual environment, or on Windows
    ```

    On macOS and newer Linux systems, `pip` on its own stops with `externally-managed-environment`. Use [pipx](https://pipx.pypa.io/), uv or the one line above.

=== "From source"

    For contributors:

    ```bash
    git clone --recurse-submodules https://github.com/invincible2511/titrate.git
    uv tool install ./titrate
    ```

    `--recurse-submodules` matters: the skills come from a submodule, and without it the install has none.

The one line above goes straight on to the [guided setup](#3-connect-your-ai-tools). Then open a new terminal, because the one you used does not know the `titrate` command yet, and check that it works:

```bash
titrate --version
titrate list --role teacher
```

!!! tip
    `uv tool install` gives you a lasting `titrate` command. Hooks and MCP servers call that command, so a one-off `uvx` run is not enough to connect your tools.

## 2. Try the router

Ask Burette which skill a request needs. Nothing is sent anywhere; it runs on your machine.

```bash
titrate find "I need to write a firm but polite email to my landlord about the broken heating"
```

```text
drafting-difficult-emails  (15.81)
  Drafts a hard email, such as saying no, chasing a late reply, apologising, raising a problem or delivering bad news, in two tone variants with subject lines.
  ~/.../skills/general/drafting-difficult-emails/SKILL.md
```

A request that needs no skill gets no suggestion:

```bash
titrate find "what is the capital of France"
```

```text
No skill needed for this request.
```

## 3. Connect your AI tools

The easiest way is the guided setup. In a terminal, run `titrate` on its own (or `titrate setup`). `uvx titrate-ai` starts the same setup without installing anything first, and offers to install the `titrate` command your tools will call.

```text
Welcome to Titrate
Skills, memory, teamwork and protection for your AI tools. Free, and it all stays on this computer.

AI tools found: Claude Code, Cursor

Recommended adds about 1,500 tokens to each AI session. You can switch parts off later.

How would you like to set it up?
  > Recommended: skills, memory, session sharing and overload protection
    Let me choose
```

Move with the arrow keys and press Enter. **Recommended** suits most people. **Let me choose** asks about each part, and about which skills you want. You can change all of it later in the [dashboard](how-to/use-the-dashboard.md).

It shows what it will change and asks before going ahead. Nothing is changed until you say yes.

### Without questions

For scripts, or if you prefer flags, see what would change first:

```bash
titrate install --dry-run
```

Then connect:

```bash
titrate install --recommended   # skills, memory, session sharing and overload protection
titrate install                 # only skills; add --memory, --coord or --gate for more
```

It lists what it will change and asks before going ahead (`--yes` skips the question). Titrate adds a hook to Claude Code and an MCP server entry to each other supported tool it finds. It backs up every settings file before changing it and records each change, so [uninstall](how-to/uninstall.md) can undo exactly what it did.

## 4. Check the result

From now on, `titrate` on its own opens a home screen: what is connected and switched on, and a menu to open the dashboard, find a skill, change the setup, check for problems or update.

```bash
titrate
```

For every detail, run `titrate doctor`. It shows the token cost of each way of using Titrate, the AI tools it found, and where Titrate is now connected.

## 5. Keep it up to date

```bash
titrate update
```

It works out how you installed Titrate, shows the command it will run, and asks first. Your AI tools can stay open; restart them afterwards to use the new version.

## Next steps

- [Your first session](tutorial.md): a five minute tutorial
- [Connect Claude Code](how-to/connect-claude-code.md) in detail
- [Connect Cursor, VS Code, OpenCode and other MCP tools](how-to/connect-mcp-tools.md)
- [Route only the skills for your work](how-to/choose-packs.md)
- [Troubleshooting](how-to/troubleshooting.md), if something does not work
