---
title: Rate limit headers and the 429 response
description: What clients see when they are being throttled
type: reference
tags: [api, rate-limiting]
---
Every response has RateLimit-Limit, RateLimit-Remaining and RateLimit-Reset.
Over the limit we return 429 with a Retry-After header in seconds and the error code rate_limited.
The default limit is 100 requests per 10 seconds per API key. Bulk endpoints count as 10.
