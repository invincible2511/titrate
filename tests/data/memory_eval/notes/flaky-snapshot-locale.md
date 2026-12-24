---
title: Snapshot tests differ by machine locale
description: Why number and date formatting in snapshots changed between developers
type: root-cause
tags: [flaky-test, snapshots, locale]
---
Snapshots showed 1.234,50 on one laptop and 1,234.50 on others.
The formatter used the system locale when no locale was passed.
Fix: the test setup sets LANG and the formatter's default locale to en-US, and components always pass an explicit locale.
