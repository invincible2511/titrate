---
title: Integration tests fighting over a fixed port in CI
description: Root cause of address already in use errors in the integration job
type: root-cause
tags: [flaky-test, ci, networking]
---
Error: EADDRINUSE on 8080 in about 5 percent of CI runs.
Two test files each started the stub server on 8080, and CI runs files in parallel.
Fix: bind to port 0, read the assigned port back and pass it to the client under test.
Same rule for the fake SMTP server.
