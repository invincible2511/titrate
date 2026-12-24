---
title: Stored XSS through markdown in comments
description: Security fix for script running from user comments
type: root-cause
tags: [security, xss, markdown]
---
Comments are written in markdown. The renderer allowed raw HTML, so a comment with a script tag or an onerror attribute ran for anyone who viewed it.
Fix: render with raw HTML turned off, then sanitize the output with an allow list of tags and attributes.
Also added a Content Security Policy without unsafe-inline on the app pages.
Old comments were re-rendered.
