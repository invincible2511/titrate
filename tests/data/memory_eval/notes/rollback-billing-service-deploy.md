---
title: Rolling back a bad billing-service release
description: How to return billing-service to the previous version when a release misbehaves
type: runbook
tags: [deploy, rollback, billing-service]
---
Do not try to fix forward during business hours if invoices are failing.
1. Re-run the release workflow with the previous image sha (find it in the release channel history).
2. If the release included a migration, check it is backward compatible. Billing migrations must be expand only, so the old code should still work.
3. Confirm the error rate drops within 10 minutes.
4. Open an incident ticket even if it was quick.
helm rollback also works, but the workflow keeps the audit trail.
