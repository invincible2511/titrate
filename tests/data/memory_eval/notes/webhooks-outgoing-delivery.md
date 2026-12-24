---
title: Delivering webhooks to customer endpoints
description: Retry schedule, signing and payload rules for the webhooks we send
type: decision
tags: [api, webhooks]
---
We POST a JSON event with id, type, created_at and data.
Each request is signed with HMAC SHA256 using the customer's endpoint secret, in the Webhook-Signature header with a timestamp.
Retries back off over 3 days (about 15 attempts). An endpoint that fails for 3 days in a row is disabled and the account owner gets an email.
Customers can replay events from the dashboard for 30 days.
