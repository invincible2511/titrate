---
title: Parallel test workers overwriting the same temp file
description: Why export tests failed when run with several workers
type: root-cause
tags: [flaky-test, parallel, filesystem]
---
The export tests wrote to /tmp/export.csv. With pytest-xdist and several workers, two tests wrote the same file at once.
Fix: use the tmp_path fixture so each test gets its own directory.
Same for any test that writes files: never hardcode a path.
