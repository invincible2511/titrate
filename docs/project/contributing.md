---
description: "How to help with Titrate: set up a checkout, run the tests, send a pull request, add a skill to the library, and how releases are made."
---

# Contributing

Thank you for helping. Everyone taking part follows the [code of conduct](code-of-conduct.md). Titrate has two repositories:

- **Skills** live in [ai-skills-library](https://github.com/invincible2511/ai-skills-library). To add or improve a skill, its trigger cases or its dev and held-out requests, follow that repository's contributing guide.
- **The engine** (router, commands, hooks, MCP server, installer, docs) lives in [titrate](https://github.com/invincible2511/titrate).
- **The memory** (notes, search, recall, backups) lives in [titrate-second-brain](https://github.com/invincible2511/titrate-second-brain), a package Titrate installs and uses.

## Working on the engine

```bash
git clone --recurse-submodules https://github.com/invincible2511/titrate.git
cd titrate
pip install -r requirements-dev.txt -e .
python -m pytest -q tests
ruff check src tests tools
```

Before opening a pull request:

- every test passes, including the accuracy guards in `tests/test_accuracy.py`;
- if you changed a command or option, run `python tools/build_cli_docs.py` to refresh the command reference;
- if you changed what users see, update the docs and `CHANGELOG.md`;
- a feature should make Titrate easier, more accurate, better or leaner.

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/): a first line such as `fix(router): keep hints when packs are chosen`, at most 72 characters, then a blank line and any detail. To have git check each message as you commit, opt in once per clone:

```bash
git config core.hooksPath .githooks
```

CI runs the tests on Linux and Windows for every push and pull request. macOS has its own workflow, `.github/workflows/macos.yml`, which runs weekly, on release tags and from **Actions > macOS > Run workflow**, because macOS runners can queue for hours and should never hold up a pull request.

The docs site is built by `.github/workflows/docs.yml` and published to GitHub Pages from `main`. On a fork, set **Settings > Pages > Source** to **GitHub Actions** once to publish your own copy.

## Reporting a misfire

If Burette suggested the wrong skill, or none when one clearly fits, open an issue with the request you typed and the skill you expected. Misfires become new test cases, so the same mistake cannot come back unnoticed.

## Releasing (maintainers)

1. Run `python tools/release.py cut`. It turns the dev version (`0.7.0.dev0`) into the release in `pyproject.toml`, moves the `Unreleased` notes in `CHANGELOG.md` under the version with today's date, and rebuilds the npm package page from `README.md`. It refuses if there are no notes, the versions disagree, or an `Added` entry has no link to its docs page.
2. Commit, push, wait for CI to pass, then push a tag such as `v0.7.0`.
3. The release workflow checks the tag matches both versions, builds and tests the package, publishes it to PyPI through trusted publishing (no stored tokens), publishes the npm launcher the same way, and creates a GitHub release with build provenance and the changelog notes.
4. Approve both deployments, PyPI and npm, in the one review the release run asks for. npm publishes once PyPI serves the version, because the launcher runs it.
5. Merge the pull request the run opens to point the Claude Code plugin at the new version. It waits until PyPI has the version, because the plugin is read from `main` and runs that release; the plugin tests have already passed in the run.
6. Nothing else: [homebrew-titrate](https://github.com/invincible2511/homebrew-titrate) and [scoop-titrate](https://github.com/invincible2511/scoop-titrate) check PyPI every day, and each updates and tests its own package when a new version appears. To update them at once, run their **Update** workflow from the Actions tab.
7. Open the next version with `python tools/release.py start 0.8.0`.

The npm package page is built from the opening line and Features list of `README.md`, which PyPI shows, so the two cannot drift apart. After editing either, run `python tools/release.py readme`; a test fails until you do.

Every run of CI also puts the router's accuracy, the skill audit and Titrate's token costs on the run's summary page, and audits the dependencies for known vulnerabilities.
