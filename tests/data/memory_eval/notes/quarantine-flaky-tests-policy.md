---
title: How we quarantine flaky tests
description: Team rule for what to do with a test that fails at random
type: decision
tags: [flaky-test, process, ci]
---
Anyone may quarantine a flaky test, but must open a ticket with the failing run link in the same PR.
Quarantined tests run in a separate non blocking job so we still see them.
The test owner has two weeks to fix or delete it. After that the team lead decides.
Never just add a skip with no ticket, and do not add automatic retries to the main job.
