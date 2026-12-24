---
title: Verifying signatures on incoming webhooks
description: How we check that webhooks from the payment provider really come from them
type: runbook
tags: [security, webhooks, payments]
---
Verify the HMAC signature header against the raw request body with the endpoint secret, before parsing the JSON.
Use a constant time comparison.
Reject the request if the signed timestamp is more than 5 minutes old, to stop replays.
Store the event id and ignore duplicates; providers send the same event more than once.
Written after we found the endpoint accepted unsigned requests because of a staging config.
