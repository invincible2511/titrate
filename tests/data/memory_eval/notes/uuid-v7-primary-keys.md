---
title: New tables use UUIDv7 primary keys
description: Current rule for the primary key type on new tables
type: decision
tags: [database, postgres, primary-keys]
supersedes: ["bigint-serial-primary-keys"]
---
New tables use uuid primary keys generated as UUIDv7 in the application.
UUIDv7 is time ordered, so inserts stay close together in the index, unlike random v4.
Ids can be created before the insert, which helps idempotent retries and merging data from the offline mobile client.
Existing bigserial tables are not being converted.
Do not expose sequential ids in URLs anymore.
