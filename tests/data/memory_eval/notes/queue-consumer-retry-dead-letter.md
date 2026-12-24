---
title: Retries and dead letter queue for message consumers
description: How failing messages are retried and parked so they do not loop forever
type: decision
tags: [queues, retries, dead-letter]
---
Consumers retry a message up to 5 times with delays of 10s, 1m, 5m, 30m and 2h.
After that the message goes to the dead letter queue for that topic and an alert fires.
Messages that can never succeed (bad schema) go straight to the dead letter queue.
Replay them with the dlq-replay script after the fix is deployed.
Handlers must be idempotent because delivery is at least once.
