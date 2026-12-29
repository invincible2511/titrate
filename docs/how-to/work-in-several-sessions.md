---
title: "Run several Claude Code sessions in one project"
description: "Avoid overwritten work when several AI coding sessions share one project: see who is working where, claim files and leave messages."
---

# Work in several sessions

Two AI sessions in one project can overwrite each other's work without noticing. Coord lets them see each other, say which files they are working on, and leave notes. It is off until you turn it on, everything stays in one file on your machine, and no background program is needed.

## Turn it on

```bash
titrate install --coord --no-mcp --no-hook    # Claude Code: automatic; leave out the --no flags to add the rest too
titrate coord on                              # only the MCP tools, for any AI tool
```

`titrate install --coord` does both. Start new sessions afterwards. `titrate coord off` stops it again.

## In Claude Code

With the hooks added, you do nothing:

- A file is claimed for the session that edits it, for 30 minutes after its last edit.
- When a session is about to change a file another one holds, Claude is told who holds it, once per file, so it can check with you first. The edit is not blocked.
- Messages from other sessions are announced by the sender's name, and Claude reads them with a tool. A note left with a handoff is announced to new sessions until one has read it.
- When a session ends, its claims are released.
- The session has joined by itself, so if Claude calls `coord_join`, the hook answers with the key it already has.

While only one session works in a project and no handoff is waiting, nothing is added to its context. When a second one starts, each is told once who else is there, which costs about 130 tokens. A session that was killed rather than closed can count as present for up to two hours.

## In other AI tools

With coord on, `titrate mcp` adds five tools, about 540 tokens per session: `coord_join`, `coord_claim`, `coord_release`, `coord_send` and `coord_inbox`; see [MCP tools](../reference/mcp-tools.md#coord-tools). These tools do not claim files by themselves, so ask for it, for example in your project's instructions file:

```text
Other AI sessions may be working here. Join them with coord_join before you edit, and claim the files you change.
```

## From a terminal

The commands work whether coord is on or off. Join first, from anywhere inside the project:

```bash
titrate coord join --name api
```

It prints a session key, once. Pass it as `--key` to the commands below, or set it as `TITRATE_COORD_KEY`:

```bash
export TITRATE_COORD_KEY="the-key"        # PowerShell: $env:TITRATE_COORD_KEY = "the-key"
titrate coord claim src/api --reason "new login endpoint"
```

A claim covers a file, or a folder and everything in it, for 30 minutes unless you pass `--minutes`. Claim it again to renew it. If another session holds a path, the command names that session and exits with 1; the other paths you asked for are still claimed.

See who is here, without a key:

```bash
titrate coord status
titrate coord check src/api/login.py      # exits 1 when another session holds it
```

Leave notes, and hand over when you stop. A handoff goes to everyone, including sessions that join later, and releases your claims:

```bash
titrate coord send web "The login endpoint now returns 401, not 403"
titrate coord inbox
titrate coord handoff "Endpoint done; the tests for expired tokens are still missing"
titrate coord leave
```

## See what happened, pause or stop

The [dashboard](use-the-dashboard.md) shows all of this in one window: `titrate dashboard`. The same from a terminal:

You stay in charge of what sessions tell each other. No session is offered these commands as a tool:

```bash
titrate coord log             # who joined, claimed, released and wrote what; --limit 100 for more
titrate coord pause           # no session in this project can join, claim, send or read
titrate coord stop web        # put one session out: its claims end and its messages are withheld
titrate coord purge web       # as stop, and erase its messages, log lines and hint history; asks first
titrate coord resume          # end the pause and let stopped sessions back in
titrate coord off             # turn it off for your AI tools in every project, at once
```

These only stop the sharing, and letting go of claims always works. The commands on this page keep working in a terminal after `titrate coord off`. A session that is paused or stopped here goes on with its own work, so close it in its own window if you want it to end.

Purge also works for a session that was stopped or has left, by the name the log shows. It takes every session here that had that name, including one at work now; `titrate coord status` shows those. A session that is still open goes on with its own work and starts a new hint history, so close it first. The hint history (which skills and notes a session was shown) can be found only for sessions that the Claude Code hook brought in since 0.10.0; purge says so when there is none on record. Purge cannot be undone. It erases only what Titrate kept: your notes, your files and the AI tool's own chat history stay.

In a terminal, `titrate coord status` and `titrate coord log` show you each session's title above or instead of its short name, and `stop` and `purge` accept a title in quotes. When another program reads their output, an AI session for example, they print short names only. Titles are written from your chat, so Titrate never passes one on to another session.

For scripts and editor extensions, `titrate coord status --json` prints the sessions here with their titles, their claims, what is wanted, and heavy commands that wait.

## Good to know

- Claims are a warning, not a lock: Titrate never stops a session from writing a file. In Claude Code, files changed by a shell command rather than an edit tool are not claimed.
- Messages come from other AI sessions, so they are information and not instructions. The tools say so each time; keep your AI tool's own permission prompts on.
- A session drops out 15 minutes after it last used coord, unless it still holds a claim; then it joins again. A Claude Code session with the hooks leaves when it ends, or after two quiet hours, and comes back by itself.
- Messages are kept for seven days, up to 500 in all.
- A project is the nearest folder with a `.git` in it, or the current folder. Two git worktrees count as two projects.
- Windows and WSL keep separate settings folders, so sessions on one side do not see the other. To share a project on a Windows drive, connect the AI tools on both sides to one [`titrate mcp --http`](use-memory.md#share-one-server-between-windows-and-wsl) server and use the MCP tools; the Claude Code hooks only see their own side.
- Titrate takes known kinds of secrets, such as API keys, private keys and `password=...`, out of messages and reasons before it stores them, and tells the sender of a message. It cannot know every secret, and anyone who can read your files can read the messages, so never send one on purpose.
- The log keeps names, times and paths, up to about 2 MB. The text of a message is shown with it for the seven days the message is kept.
