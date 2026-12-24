# Contributing

Thank you for helping. Everyone taking part follows the [code of conduct](code-of-conduct.md). Titrate has two repositories:

- **Skills** live in [ai-skills-library](https://github.com/invincible2511/ai-skills-library). To add or improve a skill, its trigger cases or its dev and held-out requests, follow that repository's contributing guide.
- **The engine** (router, commands, hooks, MCP server, installer, docs) lives in [titrate](https://github.com/invincible2511/titrate).

## Working on the engine

```bash
git clone --recurse-submodules https://github.com/invincible2511/titrate.git
cd titrate
pip install -r requirements-dev.txt -e ".[mcp]"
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

1. Move the `Unreleased` notes in `CHANGELOG.md` under the new version with today's date, and set the same version in `pyproject.toml` and `npm/package.json`.
2. Commit, then push a tag such as `v0.5.0`.
3. The release workflow checks the tag matches both versions, builds and tests the package, publishes it to PyPI through trusted publishing (no stored tokens), publishes the npm launcher once npm trusted publishing is set up, and creates a GitHub release with build provenance and the changelog notes.
4. Once the new version is on PyPI, point the Claude Code plugin at it in a follow-up commit: the version in `plugins/titrate/.claude-plugin/plugin.json`, the pins in its `hooks/hooks.json` and `.mcp.json`, and the pin in `docs/how-to/connect-claude-code.md`. Tests keep these in step. The plugin is read from `main`, so moving it earlier would point users at a version that does not exist yet.
5. Update the version, URL and SHA-256 in [homebrew-titrate](https://github.com/invincible2511/homebrew-titrate) (`Formula/titrate.rb`, from the sdist) and [scoop-titrate](https://github.com/invincible2511/scoop-titrate) (`bucket/titrate.json`, from the wheel), using the hashes PyPI lists for the release. Each repository's test installs and runs the new version.

Every run of CI also puts the router's accuracy, the skill audit and Titrate's token costs on the run's summary page, and audits the dependencies for known vulnerabilities.
