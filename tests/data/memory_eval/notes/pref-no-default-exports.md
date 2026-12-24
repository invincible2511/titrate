---
title: Named exports only in TypeScript
description: Why I avoid default exports in TypeScript code
type: preference
tags: [tooling, typescript]
---
Use named exports everywhere; no export default.
Names stay consistent across imports, and renames and auto imports work better.
Exception: files where a framework requires a default export (some config files and route modules).
The lint rule import/no-default-export is on in the shared config.
