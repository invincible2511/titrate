---
title: Keep pull requests small
description: My rule of thumb for PR size and when to split
type: preference
tags: [tooling, code-review, pull-requests]
---
Aim for under 400 changed lines, not counting generated files and lockfiles.
If it is bigger, split it: refactor first, then the behaviour change, then cleanup.
Big mechanical changes (renames, formatting) go in a PR of their own with nothing else.
Stack dependent PRs instead of one huge branch.
