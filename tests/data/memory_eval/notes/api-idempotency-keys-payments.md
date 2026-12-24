---
title: Idempotency keys on payment creation
description: How clients can retry POST requests that create payments without creating duplicates
type: decision
tags: [api, idempotency, payments]
---
POST /payments and POST /refunds require an Idempotency-Key header (a UUID the client generates).
We store the key with the response for 24 hours. A repeat with the same key returns the stored response.
The same key with a different body returns 422 with code idempotency_key_reused.
Added after the double charge incident.
