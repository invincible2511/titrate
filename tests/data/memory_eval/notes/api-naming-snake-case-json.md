---
title: JSON field names are snake_case
description: Naming convention for request and response fields
type: decision
tags: [api, naming, json]
---
All JSON fields are snake_case: created_at, customer_id.
The web client converts to camelCase in its API layer; do not change the server for it.
Booleans start with is_ or has_. Ids end in _id. Lists are plural nouns.
