---
title: Retry policy for outbound HTTP calls
description: How our services retry calls to partner and third party APIs
type: decision
tags: [api, retries, http-client]
---
Retry only on timeouts, connection errors, 502, 503, 504 and 429.
At most 3 attempts, with exponential backoff starting at 200 ms and full jitter. Respect Retry-After.
Only retry non idempotent requests (POST) when the partner supports idempotency keys.
Per call timeout 5 seconds, total budget 15 seconds.
Use the shared http client wrapper; it has this built in.
