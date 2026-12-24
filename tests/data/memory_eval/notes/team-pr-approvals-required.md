---
title: How many approvals a pull request needs
description: Required reviewers before merging, by repo
type: decision
tags: [team, code-review, pull-requests]
---
billing-service and auth-service need two approvals, one of them from the owning team.
Everything else needs one approval.
Infra and prod values changes need one approval from the platform group, enforced by code owners.
Never merge a PR that has unresolved comments, even with approvals.
