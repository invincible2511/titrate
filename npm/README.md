# titrate-ai

**Exactly enough context.** Titrate gives Claude Code, Cursor and any other MCP tool 120 tested skills that load only when a task needs them, so every session stays lean.

- **120 skills** in 20 packs: everyday tasks, developers, testers, product and people managers, designers, writers, teachers, students, job seekers, small businesses, sales, support, mechanics, electricians, healthcare and finance admin, researchers, paralegals, and HR and recruiting, plus curated skills for developers and operations. They come from [ai-skills-library](https://github.com/invincible2511/ai-skills-library).
- **Automatic hints** in Claude Code, and `find_skill` and `get_skill` MCP tools for any MCP client.
- **Memory, if you want it**: `titrate memory on` keeps notes as plain Markdown files on your machine. Claude Code gets a short pointer when a note clearly matches a request, and any MCP client can search the notes.
- **A dashboard for your AI sessions**: `titrate ui` shows who is at work, which files each session holds and what every feature costs, and lets you decide when two want the same file.
- **Measured accuracy**, guarded by tests that fail if a release gets worse.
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
