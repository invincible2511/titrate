---
title: Migration lock blocked writes to orders
description: Incident where a schema change took a lock that stopped all writes to a busy table
type: root-cause
tags: [incident, postgres, migrations, locks]
---
A migration added a column and an index on orders in one transaction.
The plain CREATE INDEX held a lock that blocked writes for 6 minutes, and requests queued up behind it.
Rules since then:
- indexes are created concurrently in their own migration
- lock_timeout is set on every migration
- big table changes are reviewed by someone from data platform.
