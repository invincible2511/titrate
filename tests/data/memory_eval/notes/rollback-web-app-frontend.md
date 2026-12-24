---
title: Reverting the web-app frontend bundle on the CDN
description: How to point the CDN back at the previous static build of the web app
type: runbook
tags: [deploy, rollback, web-app, cdn]
---
The frontend is static files in a bucket behind the CDN; each build goes to its own folder named by git sha.
1. Find the previous sha in the deploy log.
2. Point "current" at it with the frontend release script: ./scripts/promote <sha>.
3. Purge the CDN cache for index.html only. Hashed assets do not need purging.
4. Hard refresh and check login and checkout.
Takes about 3 minutes end to end. No backend change needed.
