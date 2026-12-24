---
title: SQL injection in the custom report filter
description: Security fix for user text that was put straight into a report query
type: root-cause
tags: [security, sql-injection, reports]
---
The custom reports page built its WHERE clause by joining user supplied filter text into the SQL string.
Found in a pen test: a crafted filter could read other tenants' rows.
Fix: filters are parsed into a small allowed set of fields and operators, and values are passed as query parameters.
Sort column names are checked against an allow list, since they cannot be parameters.
Added a semgrep rule that flags string formatting passed into execute().
