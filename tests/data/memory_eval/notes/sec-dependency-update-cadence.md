---
title: Weekly dependency updates and audit
description: How often we update dependencies and handle vulnerability reports
type: decision
tags: [security, dependencies, supply-chain]
---
The update bot opens grouped PRs every Monday; whoever is on support duty merges them if CI passes.
Critical or high vulnerabilities with a fix are patched within 7 days, others in the next weekly batch.
Major version bumps get their own PR and a human review.
New dependencies need a short note in the PR on why, and who maintains them.
