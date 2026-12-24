---
title: Path traversal in the file download endpoint
description: Security fix for a download URL that could read files outside the uploads folder
type: root-cause
tags: [security, path-traversal, files]
---
GET /files?name= joined the name onto the uploads directory, so name=../../etc/passwd worked.
Fix: files are looked up by id in the database, never by a name from the request. Where a path cannot be avoided, resolve it and check it is still inside the base directory.
Files are served from object storage now anyway.
