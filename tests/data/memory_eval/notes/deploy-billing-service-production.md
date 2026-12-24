---
title: Deploying billing-service to production
description: Step by step for a normal billing-service release, including the checks after
type: runbook
tags: [deploy, billing-service, production]
---
1. Make sure the release PR is merged to main and the CI build is green.
2. Approve the production environment in the release workflow. Only people on the billing rota can approve.
3. Watch the rollout on the dashboard; pods are replaced two at a time.
4. Smoke test: create a test invoice on the internal tenant and check it reaches "issued".
5. Post the version and changelog link in the release channel.
If the error rate stays above 1 percent for 5 minutes, roll back (see the rollback note).
