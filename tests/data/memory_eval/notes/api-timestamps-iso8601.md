---
title: Timestamps in API payloads are ISO 8601 in UTC
description: Date and time format for API requests and responses
type: decision
tags: [api, time, conventions]
---
Timestamps are ISO 8601 strings in UTC with a Z suffix and millisecond precision, like 2026-03-01T14:05:09.123Z.
Calendar dates without a time are YYYY-MM-DD.
Never send unix epoch numbers in public APIs. Internal events may use them but the field name must end in _ms.
