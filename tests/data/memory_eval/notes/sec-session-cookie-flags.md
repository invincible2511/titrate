---
title: Session cookie flags
description: Required attributes on the session cookie
type: decision
tags: [security, cookies, sessions]
---
Session cookie: Secure, HttpOnly, SameSite=Lax, Path=/, and no Domain attribute so it stays on the exact host.
Use the __Host- name prefix so browsers enforce those rules.
Lifetime is 12 hours idle and 7 days absolute. Rotate the session id on login and on privilege change.
