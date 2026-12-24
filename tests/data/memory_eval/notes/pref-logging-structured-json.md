---
title: Structured JSON logs with a request id
description: How log lines should look in our services
type: preference
tags: [tooling, logging, observability]
---
Log one JSON object per line: timestamp, level, message, service, request_id, plus fields.
Put values in fields, not in the message string, so they can be searched.
Never log tokens, passwords or full card numbers. The logger redacts known keys, but do not rely on it.
Levels: error means someone should look, warn means unusual but handled, info is for business events, debug is off in prod.
