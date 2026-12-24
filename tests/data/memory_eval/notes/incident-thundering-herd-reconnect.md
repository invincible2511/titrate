---
title: Thundering herd of websocket reconnects after a restart
description: Incident where all clients reconnected at once when the realtime server restarted
type: root-cause
tags: [incident, websockets, reconnect]
---
Restarting the realtime server dropped about 50k connections.
Every client reconnected immediately, and the auth service fell over from the burst of token checks.
Fixes: clients reconnect with exponential backoff and random jitter, the server drains connections gradually during deploys, and the auth check is cached for 60 seconds per token.
