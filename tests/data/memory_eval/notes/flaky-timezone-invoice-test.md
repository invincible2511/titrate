---
title: Invoice date test fails in the evening
description: Root cause of a test that only failed after a certain hour of the day
type: root-cause
tags: [flaky-test, timezone, invoices]
---
test_invoice_due_date passed in the morning and failed after about 7pm local time.
The code used the local date while the expected value was built from UTC, so after UTC midnight the two dates were a day apart.
Fix: freeze time in the test and make the code take the date from the clock helper in UTC.
CI runs in UTC, so it only broke on laptops, which is why it looked random.
