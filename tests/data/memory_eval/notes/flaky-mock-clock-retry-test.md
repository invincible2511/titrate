---
title: Retry backoff test using real sleeps
description: Why the backoff test was slow and sometimes timed out
type: root-cause
tags: [flaky-test, retries, time]
---
The retry helper test really waited 1, 2, 4 and 8 seconds plus jitter. On a busy runner it went over the 30 second test timeout.
Fix: inject the clock and sleep functions and use a fake clock in tests, so it runs in milliseconds.
Also seed the jitter so the expected delays are exact.
