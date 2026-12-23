# Titrate

Exactly enough context. Titrate gives your AI tools tested skills that load only when a task needs them, so every session stays lean.

Titrate is in early development. The skills themselves live in [ai-skills-library](https://github.com/invincible2511/ai-skills-library), which you can use today with any assistant. This repository is the engine around them: it routes each request to the right skill on your own machine, with no model call, and installs only what you choose.

## What works today

```bash
titrate list                     # every skill, grouped by role
titrate list --role teacher      # one role
titrate route "write a rubric for my essay task"   # which skill a request would load, if any
```

`titrate hook claude-code` runs the same router as a Claude Code hook: a request that needs a skill gets a one-line pointer to it, and everything else costs nothing.

## Working on Titrate

```bash
git clone --recurse-submodules https://github.com/invincible2511/titrate.git
cd titrate
pip install -r requirements-dev.txt -e .
python -m pytest -q tests
ruff check src tests
```

The skills come from the `library/` submodule, pinned to a reviewed commit of ai-skills-library. Run `git submodule update --init` if the folder is empty.

## Licence

Code: [MIT](LICENSE). Bundled skills keep the licences recorded in ai-skills-library: original skills CC BY 4.0, curated skills their upstream MIT or Apache-2.0 licences.
