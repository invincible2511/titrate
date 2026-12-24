---
title: Orders stay in Postgres rather than a document database
description: Why we turned down moving order data to a document store
type: decision
tags: [database, postgres, orders]
---
The proposal was to move orders to a document database for flexible line item shapes.
We kept Postgres because:
- orders join to customers, invoices and refunds, and we report across them
- we need transactions across order and payment rows
- jsonb covers the flexible line item metadata
Revisit only if write volume goes past what one primary can take, which is far off.
