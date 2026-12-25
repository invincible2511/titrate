"""Set the version files and the npm package page for a release, so none of them is edited by hand.

    python tools/release.py start 0.8.0   # after a release: pyproject 0.8.0.dev0, npm/package.json 0.8.0
    python tools/release.py cut           # before tagging: pyproject 0.8.0, CHANGELOG dated, npm README rebuilt
    python tools/release.py check         # the versions agree and the npm README is current (a test runs this)
    python tools/release.py readme        # rebuild npm/README.md after editing README.md

The npm README is built from the main README's opening line and Features list, which PyPI shows, so the two package
pages cannot drift apart. tests/test_release.py fails if npm/README.md is out of date: run `cut` or `readme`.
"""

from __future__ import annotations

import datetime
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE = re.compile(r"\d+\.\d+\.\d+")

NPM_README = """\
# titrate-ai

{intro}

{features}

## Use

You need Node.js 18 or later and [uv](https://docs.astral.sh/uv/).

```bash
npx titrate-ai                                    # guided setup
npx titrate-ai doctor                             # token costs and what is connected
npx titrate-ai route "plan my week"               # which skill a request would load
```

This package is a small launcher. It runs the [titrate-ai](https://pypi.org/project/titrate-ai/) Python package of \
the same version through uv, and is published from GitHub with provenance. To install the `titrate` command itself, \
use `uv tool install "titrate-ai[mcp]"`, Homebrew or Scoop: see \
[Install](https://invincible2511.github.io/titrate/get-started/).

## Links

- Guide: [invincible2511.github.io/titrate](https://invincible2511.github.io/titrate/)
- Source and issues: [github.com/invincible2511/titrate](https://github.com/invincible2511/titrate)
- Licence: MIT
"""


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _write(name: str, text: str) -> None:
    (ROOT / name).write_text(text, encoding="utf-8", newline="\n")


def _write_all(texts: dict[str, str]) -> None:
    """Writes only after every new text is built and checked, so a refusal never leaves a half-done release."""
    for name, text in texts.items():
        _write(name, text)


def version() -> str:
    return tomllib.loads(_read("pyproject.toml"))["project"]["version"]


def npm_version() -> str:
    return json.loads(_read("npm/package.json"))["version"]


def _version_texts(python: str, npm: str) -> dict[str, str]:
    """pyproject.toml and npm/package.json with the new versions, each parsed back to be sure the right line moved."""
    pyproject = re.sub(r'^(version = ")[^"]+(")', rf"\g<1>{python}\g<2>", _read("pyproject.toml"), count=1, flags=re.M)
    package = re.sub(r'^(  "version": ")[^"]+(")', rf"\g<1>{npm}\g<2>", _read("npm/package.json"), count=1, flags=re.M)
    if tomllib.loads(pyproject)["project"]["version"] != python:
        raise ValueError("could not set the version in pyproject.toml")
    if json.loads(package)["version"] != npm:
        raise ValueError("could not set the version in npm/package.json")
    return {"pyproject.toml": pyproject, "npm/package.json": package}


def npm_readme() -> str:
    """The npm README, from the main README's opening line and Features list."""
    readme = _read("README.md")
    intro = re.search(r"^\*\*Exactly enough context\.\*\*.*$", readme, re.M)
    features = re.search(r"^## Features\n\n(.*?)\n+^## ", readme, re.M | re.S)
    if not intro or not features:
        raise ValueError("README.md needs its opening line and a Features section")
    return NPM_README.format(intro=intro.group(0), features=features.group(1).strip())


def problems() -> list[str]:
    """What is out of step: the two versions, or the npm README."""
    found = []
    base = re.sub(r"\.dev\d+$", "", version())
    if npm_version() != base:
        found.append(f"npm/package.json has {npm_version()}, pyproject.toml has {version()}")
    if _read("npm/README.md") != npm_readme():
        found.append("npm/README.md is out of date with README.md")
    return found


def _key(v: str) -> tuple[int, ...]:
    return tuple(int(n) for n in v.split("."))


def start(new: str) -> None:
    """Open the next version after a release."""
    current = version()
    if not RELEASE.fullmatch(new):
        raise ValueError(f"not a release version: {new}")
    if not RELEASE.fullmatch(current):
        raise ValueError(f"{current} is not released yet; run `cut` and release it first")
    if _key(new) <= _key(current):
        raise ValueError(f"{new} is not after {current}")
    _write_all(_version_texts(f"{new}.dev0", new))


def _unreleased(changelog: str) -> str:
    match = re.search(r"^## \[Unreleased\]\n(.*?)(?=^## \[|\Z)", changelog, re.M | re.S)
    if not match:
        raise ValueError("CHANGELOG.md has no Unreleased section")
    return match.group(1)


def cut(date: str | None = None) -> str:
    """Turn the dev version into the release: version files, CHANGELOG heading and npm README. Returns the version."""
    current = version()
    match = re.fullmatch(r"(\d+\.\d+\.\d+)\.dev\d+", current)
    if not match:
        raise ValueError(f"{current} is not a dev version; run `start` first")
    new = match.group(1)
    if npm_version() != new:
        raise ValueError(f"npm/package.json has {npm_version()}, not {new}")
    changelog = _read("CHANGELOG.md")
    if re.search(rf"^## \[{re.escape(new)}\]", changelog, re.M):
        raise ValueError(f"CHANGELOG.md already has {new}")
    notes = _unreleased(changelog)
    if not notes.strip():
        raise ValueError("CHANGELOG.md has nothing under Unreleased")
    added = re.search(r"^### Added\n(.*?)(?=^### |\Z)", notes, re.M | re.S)   # one line per entry, house style
    unlinked = [line for line in (added.group(1).splitlines() if added else []) if line.startswith("- ")
                and "](" not in line]
    if unlinked:
        listed = "\n".join(f"  {line[:80]}" for line in unlinked)
        raise ValueError(f"every Added entry needs a link to its docs page:\n{listed}")
    try:
        date = datetime.date.fromisoformat(date).isoformat() if date else datetime.date.today().isoformat()
    except ValueError:
        raise ValueError(f"not a date (YYYY-MM-DD): {date}") from None
    texts = _version_texts(new, new)
    texts["CHANGELOG.md"] = changelog.replace("## [Unreleased]\n", f"## [Unreleased]\n\n## [{new}] - {date}\n", 1)
    texts["npm/README.md"] = npm_readme()
    _write_all(texts)
    return new


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    try:
        if args[:1] == ["start"] and len(args) == 2:
            start(args[1])
            print(f"started {args[1]}: pyproject {version()}, npm/package.json {npm_version()}")
        elif args[:1] == ["cut"] and len(args) in (1, 2):
            new = cut(args[1] if len(args) == 2 else None)
            print(f"cut {new}: commit, push, wait for green CI, then tag v{new}")
        elif args == ["readme"]:
            _write("npm/README.md", npm_readme())
            print("updated npm/README.md")
        elif args == ["check"]:
            found = problems()
            for problem in found:
                print(f"error: {problem}", file=sys.stderr)
            return 1 if found else 0
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
