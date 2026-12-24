---
title: Use pnpm in JavaScript repos
description: My package manager choice for JavaScript and TypeScript projects
type: preference
tags: [tooling, javascript, package-manager]
---
Use pnpm, not npm or yarn. Commit pnpm-lock.yaml only.
If a repo still has package-lock.json, convert it in its own PR.
Pin the pnpm version with the packageManager field in package.json and enable corepack.
Use pnpm --filter for workspace packages.
