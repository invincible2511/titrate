---
title: Resetting staging data back to the seed set
description: How and when the staging database is wiped and reseeded
type: runbook
tags: [staging, database, seed-data]
---
Staging is reset every Monday at 06:00 UTC by a scheduled job.
To reset by hand, run the reset-staging workflow; it drops the database, runs migrations and loads the seed fixtures.
Announce it in the team channel first, because anyone testing will lose their data.
Seed fixtures are in fixtures/seed in the main app repo. Add to them rather than creating data by hand.
