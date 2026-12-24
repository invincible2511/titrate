---
title: Rate limiting and lockout on login
description: Security fix for password guessing against the login endpoint
type: root-cause
tags: [security, authentication, rate-limiting]
---
We saw credential stuffing: thousands of login attempts a minute from many IPs.
Fix: limits per account (5 failures, then a growing delay) and per IP (50 a minute), with a captcha after repeated failures.
Do not hard lock accounts; that lets attackers lock out real users.
Same response and timing for an unknown email and a wrong password.
