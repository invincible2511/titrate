---
title: Reporting queries use the read replica
description: Which queries go to the replica and how much delay is acceptable
type: decision
tags: [database, postgres, replica, reporting]
---
Dashboards, exports and the finance reports read from the replica.
Replication lag is normally under 2 seconds and can reach a minute during bulk jobs; that is accepted for reporting.
Anything a user just wrote and expects to see (for example right after saving a form) must read from the primary.
An alert fires if lag is over 5 minutes.
