---
title: Maps provider outage and graceful fallback
description: What we did when the maps provider went down and how the app degrades now
type: runbook
tags: [incident, third-party, maps]
---
The maps provider had a 2 hour outage; the store locator page showed a blank area and the script error broke the search box too.
Now the map script loads async and its failures are caught, the page falls back to a plain list of addresses, and the provider status feed is on the incident dashboard.
Nothing to do on our side during an outage except post on the status page if it lasts over 30 minutes.
