# Titrate

[![CI](https://github.com/invincible2511/titrate/actions/workflows/ci.yml/badge.svg)](https://github.com/invincible2511/titrate/actions/workflows/ci.yml)
[![Docs](https://github.com/invincible2511/titrate/actions/workflows/docs.yml/badge.svg)](https://invincible2511.github.io/titrate/)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

**Exactly enough context.** Titrate gives your AI tools tested skills that load only when a task needs them, so every session stays lean.

Most skill collections list every skill in your AI tool's context at the start of every session. Titrate keeps that list out. Its router, Burette, runs on your machine with no model call and points the AI to a skill only when one clearly fits.

| | Standing cost per session (102 skills) |
|---|---|
| Listing every skill up front | about 11,600 tokens |
| Titrate's router hook (Claude Code) | 0, plus about 40 per hint |
| Titrate's MCP tools (any MCP client) | about 300 |

On 264 held-out requests it never learned from, Burette's hints are right 86% of the time, and the right skill is among its top three candidates 86% of the time. [How accuracy is measured](https://invincible2511.github.io/titrate/concepts/accuracy/).

## Quick start

Titrate is in early development and not yet on PyPI. Until 0.3.0, install from source:

```bash
git clone --recurse-submodules https://github.com/invincible2511/titrate.git
uv tool install "./titrate[mcp]"
titrate install     # connect the AI tools found on this machine
titrate doctor      # token costs and what is connected
```

Full guide: **[invincible2511.github.io/titrate](https://invincible2511.github.io/titrate/)**

- [Get started](https://invincible2511.github.io/titrate/get-started/)
- [Connect Claude Code](https://invincible2511.github.io/titrate/how-to/connect-claude-code/) or [other MCP tools](https://invincible2511.github.io/titrate/how-to/connect-mcp-tools/)
- [Commands](https://invincible2511.github.io/titrate/reference/cli/)
- [Privacy and your data](https://invincible2511.github.io/titrate/concepts/privacy-and-data/): no accounts, no telemetry, nothing leaves your machine

## The skills

The 102 skills come from [ai-skills-library](https://github.com/invincible2511/ai-skills-library), included here as the `library/` submodule at a reviewed commit. The library works on its own too: every skill is also a copy-paste prompt for any assistant.

## Contributing

See [Contributing](https://invincible2511.github.io/titrate/project/contributing/). Security problems: [SECURITY.md](SECURITY.md).

## Licence

Code: [MIT](LICENSE). Bundled skills keep the licences recorded in ai-skills-library: original skills CC BY 4.0, curated skills their upstream MIT or Apache-2.0 licences.
