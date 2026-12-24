---
title: Blue green cutover on the load balancer
description: How to move live traffic between the blue and green stacks with no downtime
type: runbook
tags: [deploy, load-balancer, zero-downtime]
---
We run two identical stacks, blue and green. Only one gets live traffic.
1. Deploy the new version to the idle stack.
2. Run the smoke suite against the idle stack's internal hostname.
3. Shift the listener weight to 10, 50, then 100 percent, waiting 5 minutes each time.
4. Keep the old stack running for an hour so switching back is just a weight change.
Sessions are in redis, so users are not logged out by the switch.
