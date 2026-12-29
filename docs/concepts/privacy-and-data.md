---
description: "Titrate runs on your own machine with no account, telemetry or server. See which files it keeps, what is in them and how to delete them."
---

# Privacy and your data

## Everything stays on your machine

Titrate has no accounts, no telemetry, no analytics and no server. The router runs locally and makes no network calls. Nothing Titrate holds is sent anywhere, and nothing is used to train anything.

Four details, for completeness:

- To add or remove its MCP server in Claude Code, `titrate install` and `uninstall` run Claude Code's own `claude mcp` command on your machine.
- The router hook keeps a small file per Claude Code session so it does not suggest the same skill twice. The file holds the names of the skills it suggested and, when memory recall is on, the ids of the notes it pointed to, with times, under a hashed session id. A note's id ends with the note's file name, which for a note Titrate wrote is made from its title. The file never holds your requests, only you can read it on Linux and macOS, and it is deleted after seven days.
- When you use [coord](../how-to/work-in-several-sessions.md), the names of the sessions that joined, the project folder, the files they claimed and their messages are kept in one file in a `coord` folder next to your settings, with the place of each Claude Code session file. When you look at the sessions, Titrate reads their titles from the end of those files. The title of a session that has ended or that you stopped is kept in the log, with known kinds of secrets taken out, until you purge the session. Only you can read it on Linux and macOS. Sessions drop out when they end or go quiet, and messages after seven days; the file itself is updated the next time a session uses it. A log beside it keeps session names and titles, project folders, file paths and times, but no message texts; it starts again at about 1 MB, and the one before it is kept until then.
- The [gate](../how-to/protect-your-machine.md) keeps, in a `gate` folder next to your settings, a hash of each kind of command with how long it took, and which are running now. The commands themselves are never kept.

Your AI tool is a separate matter: when it reads a skill, that text becomes part of what you send to your AI provider, under the provider's own terms.

## Your data outlives any version of Titrate

Titrate sorts every file it writes into three kinds. Upgrades and uninstalls always treat each kind the same way:

- **Your data**, such as your settings and chosen packs, is kept on upgrade, kept on reinstall, and kept on uninstall unless you choose to delete it. Your memory notes are kept even then, unless you also ask for them to be deleted.
- **Caches** can be rebuilt at any time and are removed on uninstall.
- **Integrations**, the entries Titrate adds to your AI tools, are removed cleanly on uninstall, keeping any changes you made to those files since.

See [Settings and files](../reference/configuration.md) for exact locations.

## Deleting your data

`titrate uninstall` and choosing **Delete my settings and data** removes your Titrate settings. Memory notes are deleted only when you also say yes to a separate question about them (or pass `--delete-notes`). Titrate keeps no copy anywhere else, so this cannot be undone.
