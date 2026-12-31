---
title: "A local dashboard for Claude Code and AI coding sessions"
description: "Open Titrate's dashboard to see which AI sessions are at work, who holds which file and what each feature costs, and to read and change your AI tools' notes."
---

# Use the dashboard

The dashboard shows your AI sessions at work in one window, and lets you decide when they get in each other's way. It runs on your computer only: nothing is sent anywhere, and there is no account.

```bash
titrate dashboard
```

It opens in a window of its own when Chrome or Edge is installed, and otherwise in your browser. Leave the terminal open while you use it. Press Ctrl+C to close it; it also stops by itself half an hour after its page is closed.

![The dashboard's Sessions page: three AI sessions in one project with their titles, the files each one holds, and one file that two of them want](../assets/dashboard.png)

## Sessions: who is at work

Each session has a card with the files it holds and how long it holds them. A Claude Code session goes by its title, the one you gave it with `/rename` or the one Claude Code chose. Any other goes by its tool and when it started, such as "Claude Code, started 09:40". Point at the line below the title to see its short name, which commands and messages use. The list on the left has every project with sessions in it. Sessions appear once [coord](work-in-several-sessions.md) is on; the page offers to turn it on.

Pink means that something needs you:

- **Two sessions want the same file.** Release it from the one that has it, and the other can take it. Neither is interrupted.
- **A heavy command was held back three times** by the [gate](protect-your-machine.md). Let it run once, and it starts the next time its session tries it, within ten minutes. The dashboard cannot say which command it is, because Titrate never stores commands as text. Your AI session can tell you.

**Pause sharing** stops all claims and messages in the project until you resume. **Stop** puts one session out of coord and releases its files; the AI tool itself keeps running. **Erase** does the same and also deletes what Titrate kept about that session: its messages, its lines in the log and which hints it was shown. It asks first, because it cannot be undone. Your notes stay, and so does the AI tool's own history.

## Log: what they did

Everything the sessions did, newest first, with the messages they left each other. Filter it, search it, or save a copy as a text file. Messages are kept for seven days, and known kinds of secrets are taken out before anything is stored. Choose an entry to read all of it, or to erase its session.

## Skills: what would load

Type a request the way you would to your AI tool and see which skill would load, if any, or which possible ones your AI tool would be told about. Below it you can read every skill and turn [packs](choose-packs.md) on or off.

**Your own** holds the skills and agents you [write yourself](write-your-own.md). You can try a skill with a request before you save it. What you typed stays while you look at other pages. If the file was changed in another program since you opened it, the dashboard says so instead of overwriting it, and lets you copy your text and load the newer version.

## Notes: what your AI tools remember

With [memory](use-memory.md) on, this page has every note your AI tools saved, from all projects. Search them, read them, correct them or add one of your own; what you change here is what your AI tools find next. When memory is off, the page offers to turn it on.

![The dashboard's Notes page: a list of notes from several projects, and one open note with a table, a link to another note and buttons to edit or forget it](../assets/dashboard-notes.png)

- An earlier version of a note stays, and you can bring it back.
- **Forget** takes a note away from your AI tools. You find it under **Forgotten notes** and can put it back.
- If another program changes a note while you edit it, the page says so and keeps your text.

## Settings: what it costs

The cylinder fills with the tokens that each feature adds to every session, before you type anything. Turn features on and off, the hints in Claude Code and the [specialist agents](use-agents.md) included, set your own limit, and connect the AI tools found on your computer. Changes to the settings file leave the rest of it, comments included, as you wrote it. Your AI tools pick most changes up the next time they start.

## Keyboard

Ctrl+K (Cmd+K on a Mac) searches pages, projects, skills and actions, and on the Notes page your notes. Everything can be reached with the Tab key, and the up and down arrows move through the log.

## Good to know

- `titrate dashboard --browser` opens a normal browser tab, and `titrate dashboard --no-open` only prints the address. That address works once, for two minutes.
- Run it again while it is open, and the same dashboard opens in one more window.
- Windows and WSL keep separate settings, so start it on the side where your AI tools run.
- How the page is protected from other websites and other users of the computer is described in the [security model](../concepts/security-model.md#the-dashboard).
