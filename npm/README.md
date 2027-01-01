# titrate-ai

**Skills, memory, teamwork and protection for your AI tools.** Titrate is the free, open source toolkit that finds the right skill for a task, remembers your decisions, coordinates your AI sessions, and helps keep heavy work from overloading your computer. It works with Claude Code, Cursor and any other MCP tool, and it runs on your computer.

- **129 skills** in 22 packs: everyday tasks, developers, testers, product and people managers, designers, writers, teachers, students, job seekers, small businesses, sales, support, mechanics, electricians, office administrators, data analysts, healthcare and finance admin, researchers, paralegals, and HR and recruiting, plus curated skills for developers and operations. They come from [ai-skills-library](https://github.com/invincible2511/ai-skills-library).
- **Automatic hints** in Claude Code, and `find_skill` and `get_skill` MCP tools for any MCP client.
- **Your own skills and agents**: `titrate new skill` starts one from a template, and it is found like the others.
- **21 specialist agents**, optional, for Claude Code and OpenCode: a code reviewer, a debugger, a codebase scout and more, each working in its own context.
- **Memory**, optional: your decisions stay as plain Markdown notes on your machine. Claude Code gets a short pointer when a note clearly matches a request, and any MCP client can search them. When Claude Code compacts a long session, Titrate can ask it to keep your decisions and next steps.
- **Teamwork between sessions**, optional: AI sessions in one project see each other, claim the files they work on, show up under a name you recognise, leave messages and hand work over. A session is warned, never blocked, when another one holds a file.
- **Protection from overload**, optional: when several sessions run builds and tests at once, Titrate holds commands back while your computer is nearly out of memory. Automatic in Claude Code, and `titrate run` for everything else.
- **A guard for risky commands**, optional, in Claude Code: commands that match your rules are stopped. A safety net for mistakes, not a security boundary.
- **A cheaper model for simple chores**, optional: hand them to a hosted or local model you choose.
- **A dashboard**: `titrate dashboard` shows who is at work, which files each session holds and what every feature costs, lets you decide when two want the same file, and opens the notes your AI tools keep.
- **A VS Code extension**: the [Titrate extension](https://marketplace.visualstudio.com/items?itemName=invincible2511.titrate) shows your AI sessions and their files beside your code, and searches skills and notes.
- **Measured accuracy**, guarded by tests that fail if a release gets worse.
- **Safe setup**: changes only the tools you have, backs up every settings file it edits, and `titrate uninstall` removes exactly what it added.
- **Private**: no account and no telemetry. Skills and notes are matched on your machine; only the cheaper model, if you set one up, is sent the files you give it.

Two sessions want the same file, and you decide who gets it:

![Two AI sessions want the same file. The dashboard says which one had it first, and one click releases it](https://raw.githubusercontent.com/invincible2511/titrate/main/docs/assets/two-sessions-one-file.gif)

## Use

You need Node.js 18 or later and [uv](https://docs.astral.sh/uv/).

```bash
npx titrate-ai                                    # guided setup
npx titrate-ai doctor                             # token costs and what is connected
npx titrate-ai route "plan my week"               # which skill a request would load
```

This package is a small launcher. It runs the [titrate-ai](https://pypi.org/project/titrate-ai/) Python package of the same version through uv, and is published from GitHub with provenance. To install the `titrate` command itself, use `uv tool install titrate-ai`, Homebrew or Scoop: see [Install](https://invincible2511.github.io/titrate/get-started/).

## Links

- Guide: [invincible2511.github.io/titrate](https://invincible2511.github.io/titrate/)
- Source and issues: [github.com/invincible2511/titrate](https://github.com/invincible2511/titrate)
- Licence: MIT
