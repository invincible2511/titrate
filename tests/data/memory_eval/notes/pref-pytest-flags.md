---
title: My usual pytest flags
description: The options I run pytest with day to day
type: preference
tags: [tooling, python, testing]
---
pytest -x -q --ff for normal work: stop at the first failure, quiet output, run last failures first.
Add -k <name> to narrow it down, and -n auto only for the full suite.
--lf when fixing a batch of failures.
-p no:randomly when I need a fixed order to debug.
