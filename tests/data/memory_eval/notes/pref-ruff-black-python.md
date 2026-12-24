---
title: Ruff for linting and formatting Python
description: Current Python lint and format setup, replacing flake8, isort and black
type: preference
tags: [tooling, python, lint]
supersedes: ["pref-flake8-black-python"]
---
Use ruff for both: ruff check --fix and ruff format.
Config lives in pyproject.toml under [tool.ruff]; line length 100; rule sets E, F, I, B, UP.
Do not add flake8, isort or black to new projects. Ruff replaces all three and is much faster.
Pre-commit runs ruff on staged files.
