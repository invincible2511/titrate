---
title: Memory leak in the image resizer worker
description: Root cause of the resizer worker growing until it was killed
type: root-cause
tags: [incident, memory-leak, workers]
---
Resizer pods grew to their 2 GB limit over about 6 hours and were OOM killed, which dropped the jobs in flight.
A heap profile showed decoded image buffers kept alive by a module level cache keyed by URL with no size limit.
Fix: replaced it with an LRU of 100 entries and released buffers after each job.
Also set the worker to restart after 1000 jobs as a safety net.
