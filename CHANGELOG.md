# Changelog

Notable changes to Titrate. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `tools/audit_skills.py` checks every skill: what it costs to list, whether the router finds it on requests it never learned from, and which skills it is confused with. CI shows the audit on each run's summary page, and a test fails if fewer skills pass.
- Terse descriptions for every skill, A/B tested with a model choosing skills for 350 requests: as accurate as the plain ones (96.6% against 96.0%). The 94 that lost nothing cut the cost of listing every skill from about 11,500 to about 5,100 tokens; `titrate doctor` shows both. `tools/ab_terse.py` reruns the test with any OpenAI-compatible model or a command such as OpenCode.
- A "Wrong skill or no skill" issue form and a guide, [Report a wrong skill](https://invincible2511.github.io/titrate/how-to/report-a-wrong-skill/): each report becomes a test request. A bug report form too.

### Changed

- Bundled skills now come with twelve example requests each instead of six, which Burette learns everyday wording from. Four skill descriptions now use everyday wording. On the held-out set: precision 85.8% to 91.4%, recall 53.4% to 62.6%, top-3 86.3% to 89.7%, with no more hints on requests that need no skill. 96 of 100 skills now pass the audit, up from 77 of 102.

### Removed

- Two curated skills that overlapped others: `java-architect` (use `spring-boot-engineer`, which covers the same ground) and `sre-engineer` (rarely found; its requests went to `observability-and-instrumentation`, `writing-incident-postmortems` and `cloud-architect`). Titrate now ships 100 skills; packs and settings need no change.

### Fixed

- The docs site is rebuilt only when something it is made from changes.
- PyPI project links: Homepage and Documentation now open the docs site, and Issues and the skill library have their own links. README links work on PyPI too.

## [0.3.0] - 2026-12-23

### Added

- The `titrate-ai` package with a `titrate` command. Skills from ai-skills-library ship inside the package, so it works offline and always matches its version.
- `titrate list` shows every skill, or one role with `--role`, as text or `--json`.
- `titrate route` shows which skills a request would load, using Burette, a local router with no model call. It learns everyday wording from each skill's example requests and speaks only when confident; `--candidates` lists the best few matches.
- `tools/eval_router.py` measures routing accuracy out-of-sample on the library's trigger cases and on held-out requests, and a test guards precision, recall, top-three candidates and false hints against regressions.
- `titrate hook claude-code` runs the router as a Claude Code hook and points to a skill at most once per session.
- `titrate mcp` runs an MCP server with two tools, `find_skill` and `get_skill`, so any MCP client can find and read skills on demand for about 300 tokens of standing context. It reads only text files inside a skill's own folder. It needs the optional extra `titrate-ai[mcp]` once the package is released.
- `titrate doctor` reports the token cost of each way of using Titrate, the AI tools found on the machine and where Titrate is connected, read only. `--budget` warns when the standing cost goes over the user's own limit.
- `titrate install` connects the AI tools found on the machine: a router hook for Claude Code and a `titrate` MCP server entry for Claude Code, Claude Desktop, Cursor, VS Code, OpenCode, Windsurf and Gemini CLI. It only touches installed tools, backs up every file first, never rewrites a file with comments or an entry it did not write, and records each change as it is made. `--packs` limits routing to chosen roles; `--dry-run` shows the plan.
- `titrate uninstall` removes exactly what install added, keeping later edits, and asks whether to keep your data (the default) or delete everything. Anything it cannot remove stays recorded so a later run can finish.
- Guided setup: `titrate setup`, or `titrate` (and `uvx titrate-ai`) with no command in a terminal, asks which skills to offer and how to connect, shows token costs and the full plan, and changes nothing until you confirm. `--packs all` clears an earlier choice of packs.
- A documentation site at https://invincible2511.github.io/titrate/ with a getting-started guide, how-to guides for each AI tool, a command reference generated from the code, concepts (how the router works, how accuracy is measured, token costs, privacy), and the project's privacy policy, terms and professional disclaimer. `SECURITY.md` explains how to report a vulnerability.
- Skills load on Windows even when the install folder plus a long skill name passes the 260 character path limit.
- One-line installers, `install.sh` (macOS, Linux, WSL) and `install.ps1` (Windows), install uv if needed and Titrate, then start the guided setup.
- A release workflow publishes to PyPI through trusted publishing, with build provenance and changelog notes on a GitHub release.
- CI puts router accuracy and token costs on each run's summary page and audits dependencies with pip-audit.
- macOS tests run in their own workflow, weekly, on release tags and on demand, so a slow macOS runner never holds up CI. Every job has a time limit.
- A code of conduct (Contributor Covenant 2.1).

### Fixed

- CI's Windows package test now installs the wheel; it never ran before because of how the interpreter path was given to uv.
- `titrate doctor` now recognises the Claude Code hook in the form `titrate install` writes, finds OpenCode and VS Code (GitHub Copilot) connections, and follows `CLAUDE_CONFIG_DIR`. It reports the MCP tools as not available, instead of failing, when the MCP extra cannot load.
- `titrate install` skips MCP entries when the MCP extra is not installed, and the entry it asks you to paste shows the full nesting for each tool.
