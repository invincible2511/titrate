---
title: Create indexes concurrently on large tables
description: How to add an index to a big table without blocking writes
type: runbook
tags: [database, postgres, indexes, migrations]
---
Use CREATE INDEX CONCURRENTLY for any table over about a million rows.
It cannot run inside a transaction, so the migration must turn off the transaction wrapper.
If it fails it leaves an INVALID index; drop it and retry.
Set lock_timeout to 5s in the migration so it gives up rather than queueing behind a long query.
Expect it to take a while: the events table took about 40 minutes.
