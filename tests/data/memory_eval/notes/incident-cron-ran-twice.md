---
title: Nightly billing job ran twice after the clock change
description: Root cause of a scheduled job running two times on the daylight saving change night
type: root-cause
tags: [incident, cron, daylight-saving]
---
The nightly invoice job was scheduled at 01:30 local time. When the clocks went back, 01:30 happened twice and the job ran twice.
It was not idempotent, so some customers got two invoice emails.
Fix: schedules are in UTC now, and the job takes a lock and records the run date so a second run does nothing.
