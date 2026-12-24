---
title: Filtering and sorting parameters on list endpoints
description: Query string conventions for filtering and ordering lists
type: decision
tags: [api, filtering, conventions]
---
Filter by field with plain params: ?status=paid&customer_id=...
Multiple values are comma separated: ?status=paid,refunded.
Ranges use suffixes: created_at_gte, created_at_lt.
Sort with ?sort=created_at, or ?sort=-created_at for descending. Only indexed fields are sortable; others return 400.
