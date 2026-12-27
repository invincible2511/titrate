---
description: "How Titrate works and why it is built this way: local skill routing, measured accuracy, low token costs, privacy and memory security."
---

# Concepts

How Titrate works and why it is built this way.

- [How Titrate works](how-it-works.md): from your request to a skill, in one picture
- [How Burette picks a skill](how-burette-works.md): local routing with no model call
- [How accuracy is measured](accuracy.md): trigger cases, a held-out set, and the numbers
- [Token costs](tokens.md): what each way of using skills costs, and why Titrate stays lean
- [Privacy and your data](privacy-and-data.md): what stays on your machine and what happens to it
- [Memory security model](security-model.md): what memory stores, who can reach it, and what Titrate defends against

## Principles

Every part of Titrate is judged against four goals, in this order:

1. **Easy to use.** One command, sensible defaults, nothing to configure unless you want to.
2. **Accurate.** Proven by tests and held-out sets, never by claims.
3. **High quality.** Reviewed, tested on Windows, macOS and Linux, documented honestly.
4. **Lean.** Few tokens, few dependencies, fast.

A feature goes in only if it makes Titrate easier, more accurate, better or leaner.
