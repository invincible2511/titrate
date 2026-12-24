---
title: Slow orders list caused by N plus one queries
description: Root cause and fix for the orders page that took seconds to load
type: root-cause
tags: [database, orm, performance, orders]
---
The orders list page took about 4 seconds for large accounts.
The query log showed one select for the orders, then one per order for the customer and one per order for the line items, hundreds in total.
Fix: eager load customer and line items with the ORM's prefetch option; it is now 3 queries.
Added a test that fails if the page runs more than 10 queries.
