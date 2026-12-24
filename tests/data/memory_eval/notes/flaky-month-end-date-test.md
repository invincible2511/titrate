---
title: Monthly report test breaks on the 31st
description: Root cause of a test that failed only on certain days of the month
type: root-cause
tags: [flaky-test, dates, reports]
---
test_monthly_summary failed on the 29th to 31st of some months.
It computed one month ago by subtracting one from the month number and keeping the day, which gives an invalid date like February 31.
Fix: use the date library's month arithmetic, which clamps to the last day of the month, and pin the date in the test.
Added test cases for January 31 and March 31.
