---
title: Removed wildcard CORS with credentials
description: Security fix for a CORS setup that let any site make logged in requests
type: root-cause
tags: [security, cors]
---
The API reflected any Origin header back in Access-Control-Allow-Origin with Allow-Credentials true, so any website could make requests with the user's cookies.
Fix: an explicit allow list of our own origins from config, with no wildcard and no reflection when credentials are allowed.
Preview environments are matched by an exact pattern, not a suffix check.
