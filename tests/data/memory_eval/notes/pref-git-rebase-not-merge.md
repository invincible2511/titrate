---
title: Rebase feature branches instead of merging main in
description: How I keep branches up to date and how PRs are merged
type: preference
tags: [tooling, git]
---
Update a branch with git fetch then git rebase origin/main, not by merging main in.
Push with --force-with-lease, never plain --force.
PRs are squash merged so main has one commit per PR.
Do not rebase a branch someone else is also pushing to; ask first.
