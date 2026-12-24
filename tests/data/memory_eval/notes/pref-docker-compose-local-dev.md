---
title: Local development with compose profiles
description: How I run backing services on my machine for development
type: preference
tags: [tooling, docker, local-dev]
---
Each repo has a compose file with profiles: db (Postgres and redis), search, and full.
docker compose --profile db up -d covers most work.
Data is in named volumes; docker compose down -v starts clean.
The app itself runs on the host, not in compose, so reloads are fast.
Ports are offset per repo (Postgres on 5433 for billing) so several can run at once.
