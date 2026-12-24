---
title: Postgres connection pool sizing for billing-service
description: Pool settings for billing-service and why, after hitting the connection limit
type: decision
tags: [database, postgres, connection-pool, billing-service]
---
billing-service goes through pgbouncer in transaction mode.
Each pod has an app side pool of 20; pgbouncer has default_pool_size 40 to the primary.
With 30 pods at peak this stays under max_connections 200, with room for admin and migrations.
Symptom when this is wrong: "sorry, too many clients already" from Postgres during traffic peaks.
Prepared statements are disabled in the driver because transaction mode does not support them.
