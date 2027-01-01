<img src="https://raw.githubusercontent.com/invincible2511/titrate/main/docs/assets/logo.svg" width="88" height="88" alt="">

# Titrate

[![PyPI](https://img.shields.io/pypi/v/titrate-ai.svg)](https://pypi.org/project/titrate-ai/)
[![npm](https://img.shields.io/npm/v/titrate-ai.svg)](https://www.npmjs.com/package/titrate-ai)
[![VS Code extension](https://img.shields.io/badge/VS%20Code-extension-1a3cf0.svg)](https://marketplace.visualstudio.com/items?itemName=invincible2511.titrate)
[![Python](https://img.shields.io/pypi/pyversions/titrate-ai.svg)](https://pypi.org/project/titrate-ai/)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](https://github.com/invincible2511/titrate/blob/main/LICENSE)

**Skills, memory, teamwork and protection for your AI tools.** Titrate is the free, open source toolkit that finds the right skill for a task, remembers your decisions, coordinates your AI sessions, and helps keep heavy work from overloading your computer. It works with Claude Code, Cursor and any other MCP tool, and it runs on your computer.

![The Titrate dashboard: AI sessions by their title, the files each one holds, and what every feature costs](https://raw.githubusercontent.com/invincible2511/titrate/main/docs/assets/dashboard.png)

## Why Titrate

Most skill collections list every skill in your AI tool's context at the start of every session, whether you need them or not. Titrate keeps that list out. Its router, Burette, runs on your machine with no model call and points the AI to a skill only when one clearly fits.

| | Standing cost per session (129 skills) |
|---|---|
| Listing every skill up front, in full | about 14,400 tokens |
| Titrate's router hook (Claude Code) | 0, plus about 90 per hint |
| Titrate's MCP tools (any MCP client) | about 300 |

Claude Code limits its own list to 1% of the model's context window. What does not fit [loses its description](https://code.claude.com/docs/en/skills), and such a skill is hard to find.

## Features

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

## Install

One line installs Titrate and sets it up. Choose **Recommended** and you are done; nothing changes until you say yes.

**Windows**, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/invincible2511/titrate/main/install.ps1 | iex"
```

**macOS, Linux and WSL**:

```bash
curl -LsSf https://raw.githubusercontent.com/invincible2511/titrate/main/install.sh | sh
```

**In VS Code**: install the [Titrate extension](https://marketplace.visualstudio.com/items?itemName=invincible2511.titrate) and set Titrate up from there.

<details>
<summary>Other ways: uv, pipx, npm, Homebrew, Scoop, Claude Code plugin</summary>

| With | Command |
|---|---|
| [uv](https://docs.astral.sh/uv/) | `uv tool install titrate-ai` |
| pipx, Python 3.11 or newer | `pipx install titrate-ai` |
| npm, needs uv | `npm install -g titrate-ai`, or `npx titrate-ai` |
| Homebrew | `brew install invincible2511/titrate/titrate` |
| Scoop | `scoop bucket add titrate https://github.com/invincible2511/scoop-titrate`, then `scoop install titrate` |
| Claude Code plugin, needs uv | `/plugin install titrate --marketplace invincible2511/titrate`, inside Claude Code |

Then type `titrate` to set it up. The plugin needs no setup.

</details>

## Usage

```bash
titrate                                                     # home screen: how things stand, and a menu
titrate dashboard                                           # sessions, skills, notes and settings in a window
titrate find "help me write a firm email to my landlord"   # which skill a request would load
titrate list --role teacher                                 # the skills in one pack
titrate memory on                                           # keep notes your AI tools can find
titrate update                                              # get the newest version
titrate uninstall                                           # remove it; asks whether to keep your data
```

Try it without installing: `uvx titrate-ai find "plan my week"`. Every command is in the [command reference](https://invincible2511.github.io/titrate/reference/cli/).

## How it works

Burette scores each request against every skill's name, description and at least twelve example requests, using word statistics computed on your machine. It suggests a skill only when the match is strong and clearly ahead of the next one, once per session for each skill. A short request can get up to three possible skills instead. When nothing fits, it adds nothing. [How Burette picks a skill](https://invincible2511.github.io/titrate/concepts/how-burette-works/).

![titrate find in a terminal: a request for a firm email finds one skill, a failing test gets two possible ones, and a question about the capital of France needs none](https://raw.githubusercontent.com/invincible2511/titrate/main/docs/assets/find-a-skill.gif)

## Supported tools

Claude Code (hints and MCP tools), and the MCP tools in Claude Desktop, Codex, Cursor, VS Code (GitHub Copilot), OpenCode, Windsurf and Gemini CLI. `titrate install` connects every one it finds. [Supported tools and installs](https://invincible2511.github.io/titrate/reference/support/).

## Accuracy

On 343 held-out requests, written from the skill descriptions alone and never used to tune it, Burette's hints are right 97% of the time, and the right skill is among its top three candidates 98% of the time. None of the held-out requests that need no skill got a hint. Memory recall is measured the same way, on its own blind set. [How accuracy is measured](https://invincible2511.github.io/titrate/concepts/accuracy/).

## Documentation

**[invincible2511.github.io/titrate](https://invincible2511.github.io/titrate/)**: [get started](https://invincible2511.github.io/titrate/get-started/), [connect Claude Code](https://invincible2511.github.io/titrate/how-to/connect-claude-code/) or [other MCP tools](https://invincible2511.github.io/titrate/how-to/connect-mcp-tools/), [use memory](https://invincible2511.github.io/titrate/how-to/use-memory/), [token costs](https://invincible2511.github.io/titrate/concepts/tokens/), and [privacy and your data](https://invincible2511.github.io/titrate/concepts/privacy-and-data/).

## Contributing

Bug reports, wrong-skill reports and pull requests are welcome: see [Contributing](https://invincible2511.github.io/titrate/project/contributing/). The skills themselves live in [ai-skills-library](https://github.com/invincible2511/ai-skills-library). Report security problems privately, as described in [SECURITY.md](https://github.com/invincible2511/titrate/blob/main/SECURITY.md).

## Licence

Code: [MIT](https://github.com/invincible2511/titrate/blob/main/LICENSE). Bundled skills keep the licences recorded in ai-skills-library: original skills CC BY 4.0, curated skills their upstream MIT or Apache-2.0 licences.
