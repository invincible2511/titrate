---
title: Shipping an urgent fix when main has unreleased work
description: How to cut a hotfix from the last release tag without shipping unfinished features
type: runbook
tags: [deploy, hotfix, git]
---
1. Branch from the last release tag: git switch -c hotfix/<name> v<last>.
2. Commit the fix with a test and open the PR against the hotfix branch.
3. Tag v<last>.1 once approved; the release workflow picks up the tag.
4. Cherry-pick the fix to main straight after so it is not lost.
Do not merge main into the hotfix branch.
