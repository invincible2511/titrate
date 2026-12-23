# Titrate

Exactly enough context. Titrate gives your AI tools tested skills that load only when a task needs them, so every session stays lean.

Titrate is in early development. The skills themselves live in [ai-skills-library](https://github.com/invincible2511/ai-skills-library), which you can use today with any assistant. This repository is the engine around them: it routes each request to the right skill on your own machine, with no model call, and installs only what you choose.

## What works today

```bash
titrate list                     # every skill, grouped by role
titrate list --role teacher      # one role
titrate route "write a rubric for my essay task"   # which skill a request would load, if any
```

The router is called Burette: like the lab tool, it dispenses exactly the drop needed. It runs on your machine with no model call, scoring each request against every skill's name, description and example requests. It speaks only when confident: on requests hidden from it during measurement, its automatic hints are right about 85 percent of the time and cover about 38 percent of requests, while the right skill is among its top three candidates about 75 percent of the time. `titrate route --candidates "<request>"` shows the best few matches without that confidence bar.

`titrate hook claude-code` runs Burette as a Claude Code hook: a request that clearly needs a skill gets a one-line pointer to it, and everything else costs nothing.

## Use it from any MCP tool

`titrate mcp` runs Titrate as an MCP server with two tools: `find_skill` returns the best few skills for a task, and `get_skill` returns one skill's full instructions. Together they cost about 300 tokens of standing context; a skill's text only enters the conversation when the AI asks for it. It needs the optional MCP package (`pip install -e ".[mcp]"` in a checkout until the first release is published).

Most MCP clients (Claude Desktop, Cursor, Windsurf and others) take a server entry like this:

```json
{ "mcpServers": { "titrate": { "command": "titrate", "args": ["mcp"] } } }
```

In Claude Code: `claude mcp add titrate -- titrate mcp`.

## Check your setup

`titrate doctor` is the Indicator: like the one in a titration, it shows the moment you are spending too much. It reports what each way of using Titrate costs in tokens, which AI tools it found on your machine, and where Titrate is already connected. It only reads, never changes anything, and checks the usual settings locations of each tool, so treat what it finds as a good guide rather than a guarantee. Add `--budget 2000` to be warned (exit code 1) when the standing cost goes over your own limit, or `--json` for scripts.

## Accuracy

Accuracy is measured, not claimed: `python tools/eval_router.py` scores the router out-of-sample on the trigger cases in ai-skills-library, hiding each request from the router before routing it, and a test fails if precision, recall, top-three candidates or false hints get worse.

## Working on Titrate

```bash
git clone --recurse-submodules https://github.com/invincible2511/titrate.git
cd titrate
pip install -r requirements-dev.txt -e .
python -m pytest -q tests
ruff check src tests tools
```

The skills come from the `library/` submodule, pinned to a reviewed commit of ai-skills-library. Run `git submodule update --init` if the folder is empty.

## Licence

Code: [MIT](LICENSE). Bundled skills keep the licences recorded in ai-skills-library: original skills CC BY 4.0, curated skills their upstream MIT or Apache-2.0 licences.
