---
title: List endpoints use cursor pagination
description: How paging works on list endpoints and why not page numbers
type: decision
tags: [api, pagination, conventions]
---
List endpoints accept limit (default 50, max 200) and cursor.
Responses include next_cursor, which is null on the last page.
The cursor is an opaque base64 of the sort key and id. Clients must not build it themselves.
We dropped offset paging because large offsets were slow and rows shifted between pages while people paged.
No total count by default; add ?include=total only where it is cheap.
