---
title: Standard make targets in every repo
description: The common commands every repo should support
type: preference
tags: [tooling, make, developer-experience]
---
make setup, make test, make lint, make fmt, make run.
They wrap whatever the language uses, so I do not have to remember per repo commands.
CI calls the same targets.
make help lists the targets with a one line description each.
