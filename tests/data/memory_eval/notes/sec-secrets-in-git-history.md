---
title: API key committed to the repo
description: What to do when a secret gets committed, from the time it happened to us
type: runbook
tags: [security, secrets, git]
---
An API key for the email provider was committed and pushed to a shared repo.
Order matters:
1. Revoke and rotate the key first. Assume it has already been copied.
2. Check the provider's logs for use of the old key.
3. Then remove it from history if needed (git filter-repo) and force push; tell everyone to re-clone.
Secret scanning now runs in pre-commit and in CI.
