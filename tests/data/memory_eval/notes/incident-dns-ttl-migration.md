---
title: Users hitting the old server after a DNS change
description: Why a hosting move left many users on the old address for hours
type: root-cause
tags: [incident, dns, migration]
---
We switched the app's A record to the new load balancer. Many users kept reaching the old servers for up to a day.
The record had a 24 hour TTL.
Lesson: lower the TTL to 60 seconds at least a day before any move, then switch, then raise it again.
Keep the old servers serving (or redirecting) until traffic on them drops to zero.
