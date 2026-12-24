---
title: SSRF through user supplied webhook URLs
description: Security fix for the server fetching internal addresses given by users
type: root-cause
tags: [security, ssrf, webhooks]
---
Customers enter a webhook URL and we send a test request to it. Someone pointed it at the cloud metadata address and got a response back.
Fix: resolve the host first and block private, loopback and link local ranges, check again after redirects (or do not follow redirects), and send from an egress proxy with its own deny list.
Do not show the response body to the user.
