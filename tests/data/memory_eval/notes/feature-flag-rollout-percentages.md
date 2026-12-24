---
title: Gradual feature rollout with flags
description: The steps and wait times we use when turning a new feature on for users
type: reference
tags: [feature-flags, rollout, release]
---
Default ramp: internal users, then 1 percent, 10 percent, 50 percent, 100 percent.
Wait at least a day between steps for anything touching payments, an hour otherwise.
Bucket by account id, not user id, so everyone in a company sees the same thing.
Remove the flag from code within two sprints of reaching 100 percent; stale flags get a ticket.
Kill switch: setting the flag to 0 takes effect within 30 seconds.
