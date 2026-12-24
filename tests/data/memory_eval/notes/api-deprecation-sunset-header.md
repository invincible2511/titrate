---
title: Retiring an endpoint with the Sunset header
description: The notice period and steps for removing a public API endpoint
type: decision
tags: [api, deprecation, versioning]
---
Announce in the changelog and email the owners of API keys that called the endpoint in the last 30 days.
From then on, responses carry a Deprecation header and a Sunset header with the removal date.
Clients get at least 90 days. Payment endpoints get 180.
Two weeks before removal, run brownouts: return 410 for one hour a day.
After the date, return 410 Gone with a link to the replacement in the error details.
