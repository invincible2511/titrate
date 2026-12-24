---
title: Monthly backup restore drill
description: How we check that the nightly database backups can really be restored
type: runbook
tags: [database, backup, disaster-recovery]
---
On the first Tuesday of each month the on-call person restores last night's backup to a scratch instance.
Check that row counts on orders and invoices are within a day of production and that the app boots against it.
Record how long the restore took in the drill log. The last few were around 50 minutes.
Delete the scratch instance afterwards; it holds real customer data.
