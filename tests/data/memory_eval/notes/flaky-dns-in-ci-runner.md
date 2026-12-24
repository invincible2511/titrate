---
title: DNS lookups timing out on CI runners
description: Root cause of random network failures in CI when fetching packages
type: root-cause
tags: [flaky-test, ci, dns]
---
Jobs failed with "could not resolve host" for the package registry a few times a day.
The self hosted runners used one internal resolver that dropped queries under load.
Fix: added a second resolver and a local caching resolver on each runner, and turned on the package manager's retry.
If it comes back, check the resolver metrics before blaming the tests.
