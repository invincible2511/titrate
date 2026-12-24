---
title: Canary releases for search-service
description: How search-service releases go to a few pods first and what to watch
type: runbook
tags: [deploy, canary, search-service]
---
search-service releases start on one canary pod out of twenty (about 5 percent of queries).
Watch for 30 minutes: p99 latency, zero result rate and error rate, all on the search dashboard.
Promote if p99 stays under 300 ms and the zero result rate moves by less than 1 point.
Abort by scaling the canary deployment to 0; no rollback needed.
The index is shared, so canaries must not change the mapping.
