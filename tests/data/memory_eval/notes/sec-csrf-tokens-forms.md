---
title: CSRF protection on server rendered forms
description: How cross site request forgery is handled for cookie based sessions
type: decision
tags: [security, csrf, forms]
---
Server rendered forms include a CSRF token tied to the session; the framework middleware checks it on POST, PUT, PATCH and DELETE.
Session cookies are SameSite=Lax as a second layer, not the only one.
JSON calls from the single page app send the token in the X-CSRF-Token header.
Endpoints that use bearer tokens instead of cookies are exempt.
