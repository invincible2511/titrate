---
title: Cache stampede on the homepage after a flush
description: Outage where clearing the cache sent all homepage traffic to the database at once
type: root-cause
tags: [incident, cache, redis]
---
Someone flushed redis to clear one bad key. Every homepage request missed at the same moment and ran the expensive query.
The database hit 100 percent CPU and the homepage timed out for about 15 minutes.
Fixes: request coalescing so only one request rebuilds a key, a small random extra on TTLs so keys do not expire together, and a script to delete a single key instead of flushing everything.
