---
title: JWT verification accepted unsigned tokens
description: Security fix after the token library accepted alg none
type: root-cause
tags: [security, jwt, authentication]
---
An internal service verified JWTs with a library call that read the algorithm from the token header. A token with alg none and no signature was accepted.
Fix: always pass the allowed algorithms explicitly (RS256 only), validate iss, aud and exp, and reject tokens without a kid.
Keys are fetched from the auth service's JWKS endpoint and cached for 10 minutes.
