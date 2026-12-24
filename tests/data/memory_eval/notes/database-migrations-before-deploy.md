---
title: Schema migrations run as their own step before the app rolls out
description: Ordering of migrations and code changes during a release
type: runbook
tags: [deploy, migrations, database]
---
Migrations run in a separate job that must finish before new pods start.
That means the code that is currently running must work with the new schema. Use expand then contract:
1. Release A adds the new column (nullable) and the code writes both.
2. Backfill.
3. Release B reads from the new column.
4. Release C drops the old column.
Never rename or drop a column in the same release that stops using it.
