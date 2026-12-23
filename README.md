# Titrate

[![PyPI](https://img.shields.io/pypi/v/titrate-ai.svg)](https://pypi.org/project/titrate-ai/)
[![Python](https://img.shields.io/pypi/pyversions/titrate-ai.svg)](https://pypi.org/project/titrate-ai/)
[![CI](https://github.com/invincible2511/titrate/actions/workflows/ci.yml/badge.svg)](https://github.com/invincible2511/titrate/actions/workflows/ci.yml)
[![Docs](https://github.com/invincible2511/titrate/actions/workflows/docs.yml/badge.svg)](https://invincible2511.github.io/titrate/)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](https://github.com/invincible2511/titrate/blob/main/LICENSE)

**Exactly enough context.** Titrate gives your AI tools tested skills that load only when a task needs them, so every session stays lean.

Most skill collections list every skill in your AI tool's context at the start of every session. Titrate keeps that list out. Its router, Burette, runs on your machine with no model call and points the AI to a skill only when one clearly fits.

| | Standing cost per session (100 skills) |
|---|---|
| Listing every skill up front | about 11,500 tokens |
| Listing every skill, A/B-tested terse descriptions | about 5,100 tokens |
| Titrate's router hook (Claude Code) | 0, plus about 40 per hint |
| Titrate's MCP tools (any MCP client) | about 300 |

On 264 held-out requests it never learned from, Burette's hints are right 91% of the time, and the right skill is among its top three candidates 90% of the time. [How accuracy is measured](https://invincible2511.github.io/titrate/concepts/accuracy/).

## Quick start

One line installs Titrate and starts a guided setup that asks which skills you want and which AI tools to connect. Nothing changes until you confirm.

```bash
# macOS, Linux, WSL
curl -LsSf https://raw.githubusercontent.com/invincible2511/titrate/main/install.sh | sh
```

```powershell
# Windows
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/invincible2511/titrate/main/install.ps1 | iex"
```

Already have [uv](https://docs.astral.sh/uv/) or pip? Any of these works too:

```bash
uv tool install "titrate-ai[mcp]"     # or: pip install "titrate-ai[mcp]"
titrate                               # guided setup
titrate doctor                        # token costs and what is connected
```

Try it without installing: `uvx titrate-ai route "help me write a firm email to my landlord"`. Remove it any time with `titrate uninstall`, which asks whether to keep your data.

Full guide: **[invincible2511.github.io/titrate](https://invincible2511.github.io/titrate/)**

- [Get started](https://invincible2511.github.io/titrate/get-started/)
- [Connect Claude Code](https://invincible2511.github.io/titrate/how-to/connect-claude-code/) or [other MCP tools](https://invincible2511.github.io/titrate/how-to/connect-mcp-tools/)
- [Commands](https://invincible2511.github.io/titrate/reference/cli/)
- [Privacy and your data](https://invincible2511.github.io/titrate/concepts/privacy-and-data/): no accounts, no telemetry, nothing leaves your machine

## The skills

The 100 skills come from [ai-skills-library](https://github.com/invincible2511/ai-skills-library), included here as the `library/` submodule at a reviewed commit. The library works on its own too: every skill is also a copy-paste prompt for any assistant.

## Contributing

See [Contributing](https://invincible2511.github.io/titrate/project/contributing/). Security problems: [SECURITY.md](https://github.com/invincible2511/titrate/blob/main/SECURITY.md).

## Licence

Code: [MIT](https://github.com/invincible2511/titrate/blob/main/LICENSE). Bundled skills keep the licences recorded in ai-skills-library: original skills CC BY 4.0, curated skills their upstream MIT or Apache-2.0 licences.
