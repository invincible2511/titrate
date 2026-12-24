---
title: API versions are chosen with a date header
description: Current rule for versioning the public API, replacing URL prefixes
type: decision
tags: [api, versioning]
supersedes: ["api-versioning-url-prefix"]
---
Clients send an Api-Version header with a release date, for example Api-Version: 2026-03-01.
If it is missing, the version pinned to their API key at signup is used.
The /v1/ prefix stays for old clients; do not add /v2/ or any new path versions.
Breaking changes are written as small transforms between dated versions so old clients keep working.
Reason: a full /v2 tree meant duplicating every endpoint for one change.
