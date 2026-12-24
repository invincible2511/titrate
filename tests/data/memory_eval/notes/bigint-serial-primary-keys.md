---
title: Use bigserial for primary keys
description: Older rule on the primary key column type for tables
type: decision
tags: [database, postgres, primary-keys]
---
All tables use id bigserial primary key.
Smaller than uuids and fast to index.
Expose them in URLs as they are.
