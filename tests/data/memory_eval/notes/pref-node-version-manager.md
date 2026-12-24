---
title: Pinning the Node version per repo
description: How the Node.js version is chosen in each project
type: preference
tags: [tooling, javascript, node]
---
Each repo has a .nvmrc with the exact version, and the engines field in package.json matches it.
The version manager switches automatically when I cd into the repo.
CI reads the same .nvmrc so local and CI match.
Upgrade Node in its own PR, never mixed with feature work.
