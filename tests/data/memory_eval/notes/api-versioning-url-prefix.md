---
title: API version goes in the URL path
description: Earlier rule for how API versions are expressed
type: decision
tags: [api, versioning]
---
All public endpoints are under /v1/.
A breaking change means a new /v2/ prefix for the affected resources.
Clients pick the version by the URL they call.
