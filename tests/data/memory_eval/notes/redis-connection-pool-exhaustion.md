---
title: Redis client pool timeouts under load
description: Why the redis client ran out of connections in billing-service and the settings we changed
type: root-cause
tags: [redis, connection-pool, billing-service, cache]
---
Symptom: "timeout waiting for connection from pool" in billing-service at peak.
Cause: one code path did a blocking pop on a queue key using the shared pool, holding connections for up to 30 seconds.
Fix: moved the blocking pop to its own small client, raised the shared pool from 10 to 32, and set a 200 ms acquire timeout so requests fail fast instead of piling up.
Redis itself was fine; CPU was under 20 percent.
