---
title: Error response body format for our HTTP APIs
description: The shape every API error response must follow
type: decision
tags: [api, errors, conventions]
---
All errors return JSON like this:
{"error": {"code": "invoice_not_found", "message": "Invoice not found", "details": []}}
code is a stable snake_case string clients can switch on. message is for humans and may change.
details lists field level problems for validation errors, for example {"field": "email", "issue": "invalid_format"}.
Put the request id in the X-Request-Id response header, not in the body.
