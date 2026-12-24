---
title: When rows are soft deleted and when they are removed
description: Rule for deleted_at versus really deleting data, including account deletion requests
type: decision
tags: [database, deletion, privacy]
---
Business records (orders, invoices) are never hard deleted; they get deleted_at and are hidden by default scopes.
Personal data is different: when a person asks for their account to be erased, we hard delete the profile and anonymise their name and email on orders within 30 days.
Soft deleted rows still count against unique constraints, so unique indexes are partial (WHERE deleted_at IS NULL).
