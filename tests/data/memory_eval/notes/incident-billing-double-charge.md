---
title: Customers charged twice after a retry storm
description: What caused duplicate card charges in billing-service and what we changed
type: root-cause
tags: [incident, billing-service, payments]
---
About 140 customers were charged twice over 40 minutes.
The payment provider was slow; our client timed out at 2 seconds and retried the charge, but the first request had gone through.
Fixes: idempotency keys on every charge request to the provider, timeout raised to 10 seconds, and retries only on connection errors.
Refunds went out the same day and support sent an apology email.
