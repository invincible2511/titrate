---
title: Tests depending on each other through shared database rows
description: Why some tests passed alone and failed in the full suite
type: root-cause
tags: [flaky-test, database, isolation]
---
Several tests created a customer with the same email, and others assumed the table was empty.
Run alone they pass; in the full suite, the order decides who wins.
Fix: every test runs in a transaction that is rolled back, and factories generate unique emails.
To find more of these, run the suite in random order a few times.
