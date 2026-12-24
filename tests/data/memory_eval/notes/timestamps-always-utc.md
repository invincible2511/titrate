---
title: Timestamps are timestamptz and stored in UTC
description: How dates and times are saved in the database
type: decision
tags: [database, time, utc]
---
All time columns are timestamptz. The database session time zone is set to UTC.
Convert to the user's time zone only for display.
For things that are really a calendar date (a birthday, an invoice due date), use the date type, not a timestamp at midnight.
