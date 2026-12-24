---
title: Editor settings for format on save
description: How my editor is set up to format code automatically
type: preference
tags: [tooling, editor]
---
Format on save is on, using the project's formatter only (prettier for JS and TS, ruff for Python).
If a project has no formatter config, format on save does nothing rather than falling back to editor defaults.
Trim trailing whitespace and insert a final newline everywhere.
Organise imports on save is off; it fights with the linters.
