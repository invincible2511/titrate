---
title: Which HTTP status codes our APIs return
description: Quick reference so services use the same codes for the same situations
type: reference
tags: [api, http, status-codes]
---
200 ok with a body, 201 created (with Location), 204 no body.
400 malformed request (bad JSON), 422 well formed but fails validation.
401 not authenticated, 403 authenticated but not allowed, 404 not found or not yours (do not leak existence).
409 conflict with the current state, for example a version mismatch or a duplicate.
429 rate limited. 503 when a dependency is down and retrying later may work.
Never return 200 with an error in the body.
