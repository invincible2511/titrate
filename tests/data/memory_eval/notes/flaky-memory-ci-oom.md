---
title: Test job killed with exit code 137 on CI
description: Root cause of test jobs dying with no output
type: root-cause
tags: [flaky-test, ci, memory]
---
Exit code 137 means the process was killed, here by the out of memory killer.
The default runner has 4 GB. The suite plus the database container went over it when the parallel worker count was set to auto.
Fix: cap workers at 4 on CI and move the integration job to the larger runner.
