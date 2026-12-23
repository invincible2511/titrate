# Changelog

Notable changes to Titrate. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- The `titrate-ai` package with a `titrate` command. Skills from ai-skills-library ship inside the package, so it works offline and always matches its version.
- `titrate list` shows every skill, or one role with `--role`, as text or `--json`.
- `titrate route` shows which skills a request would load, using Burette, a local router with no model call. It learns everyday wording from each skill's example requests and speaks only when confident; `--candidates` lists the best few matches.
- `tools/eval_router.py` measures routing accuracy out-of-sample on the library's trigger cases and on held-out requests, and a test guards precision, recall, top-three candidates and false hints against regressions.
- `titrate hook claude-code` runs the router as a Claude Code hook and points to a skill at most once per session.
- `titrate mcp` runs an MCP server with two tools, `find_skill` and `get_skill`, so any MCP client can find and read skills on demand for about 300 tokens of standing context. It reads only text files inside a skill's own folder. It needs the optional extra `titrate-ai[mcp]` once the package is released.
- `titrate doctor` reports the token cost of each way of using Titrate, the AI tools found on the machine and where Titrate is connected, read only. `--budget` warns when the standing cost goes over the user's own limit.
- Skills load on Windows even when the install folder plus a long skill name passes the 260 character path limit.
