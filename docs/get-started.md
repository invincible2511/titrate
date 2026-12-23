# Get started

This takes about five minutes: install Titrate, connect it to your AI tools, and watch it pick a skill.

## 1. Install

You need Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

=== "From source (now)"

    Titrate is not on PyPI yet. Install it from the repository:

    ```bash
    git clone --recurse-submodules https://github.com/invincible2511/titrate.git
    uv tool install "./titrate[mcp]"
    ```

    `--recurse-submodules` matters: the skills come from a submodule, and without it the install has none.

=== "From PyPI (from 0.3.0)"

    ```bash
    uv tool install "titrate-ai[mcp]"
    ```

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

See what would change first:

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

- [Connect Claude Code](how-to/connect-claude-code.md) in detail
- [Connect Cursor, VS Code, OpenCode and other MCP tools](how-to/connect-mcp-tools.md)
- [Route only the skills for your work](how-to/choose-packs.md)
