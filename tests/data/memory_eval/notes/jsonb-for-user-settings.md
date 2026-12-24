---
title: User preferences are stored in a jsonb column
description: Where per user settings like theme, language and notification choices live
type: decision
tags: [database, postgres, jsonb, users]
---
users.settings is a jsonb column, with defaults applied in the application, not in the database.
A good fit because settings are read whole, rarely queried across users, and new ones appear often.
If we ever need to filter users by a setting (for example email opt out for a campaign), that one gets promoted to a real column.
Validate the shape with the schema in the settings module before writing.
