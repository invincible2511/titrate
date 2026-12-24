---
title: Autovacuum tuning for the events table
description: Settings that stopped the append heavy events table from bloating
type: decision
tags: [database, postgres, vacuum, bloat]
---
events gets about 20M inserts a day and a nightly delete of rows older than 90 days.
The default autovacuum_vacuum_scale_factor (0.2) meant vacuum ran rarely, so dead tuples piled up and the disk kept growing.
Per table settings now: autovacuum_vacuum_scale_factor 0.01, autovacuum_vacuum_cost_limit 2000.
Longer term plan: partition by month and drop old partitions instead of deleting.
Plain VACUUM does not return space to the OS; we ran pg_repack once to reclaim it.
