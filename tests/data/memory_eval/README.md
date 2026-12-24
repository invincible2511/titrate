# Memory recall evaluation set

An independent set for measuring how well memory recall points to the right notes, and how well it stays quiet when no note applies.

## How it was made

It was written blind, from a short written brief and nothing else. The author did not read the recall code, its tests, or any real notes on this machine, so the set cannot be shaped to fit the implementation. All notes are invented. Names are generic (billing-service, web-app, search-service) and there are no real people, companies, emails or personal paths.

## Contents

- `notes/`: 120 notes, one Markdown file per note, named `<slug>.md`, with front matter (`title`, `description`, `type`, `tags`, and `supersedes` on newer notes that replace older ones).
- `queries.yml`: 150 prompts as a developer would type them, each with `expect`, the list of note slugs that should be pointed to.

Notes cover 8 topics, 15 each: deployment, database decisions, flaky test root causes, API conventions, on-call incidents, tooling preferences, security fixes and team agreements. Types: 47 decision, 34 root-cause, 16 runbook, 14 preference, 9 reference.

Queries:

- 100 should hit: 92 expect one note, 8 expect two. They are paraphrased (never a note title), 4 to 39 words long, and some are indirect, casual or misspelt.
- 50 should hit nothing: 15 everyday coding requests, 10 general questions, and 25 near misses that share words with notes (pool, cron, snapshot, webhook, rollback, holiday, invoice, idempotent) but are about something else.

There are 5 superseded pairs. Queries about them expect the newer note only, and some deliberately name the old approach (for example asking about the Jenkins job).

Hard cases are intentional: near duplicates on different subjects (billing rollback and frontend rollback, Postgres pool and Redis pool, cache stampede and reconnect herd, outgoing and incoming webhooks, the certificate outage and certificate automation, HTTP retries and queue retries).

Notes do not carry a project field. The project a note belongs to shows only in its wording.

## Rules of use

Use this set only to measure. Never use it to tune thresholds, weights or prompts. Once results on it feed back into the implementation it stops being independent and its scores mean nothing. If tuning data is needed, write a separate set.
