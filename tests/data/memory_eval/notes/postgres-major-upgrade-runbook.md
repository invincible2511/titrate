---
title: Upgrading Postgres to a new major version
description: The logical replication approach we use for major version upgrades with little downtime
type: runbook
tags: [database, postgres, upgrade]
---
1. Create an empty instance on the new version with the same settings.
2. Restore the schema only, then set up logical replication (publication on old, subscription on new).
3. Wait for the initial sync and for lag near zero. Sequences are not replicated; copy them at cutover.
4. Put the app in maintenance mode for a few minutes, copy sequences, and point the connection string at the new instance.
5. Keep the old instance for a week.
Check that every extension is available on the new version first. Last time pg_partman needed an update.
