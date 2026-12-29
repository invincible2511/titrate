---
description: "What Titrate's local AI memory stores and where, who can read or change your notes, what it defends against and what it does not."
---

# Memory security model

This page is for anyone deciding whether to trust [memory](../how-to/use-memory.md) with their notes. It covers what is stored and where, who can read and change it, what Titrate defends against, and what it does not.

## In short

- Memory is off until you turn it on. Notes are Markdown files on your computer, with a search index beside them. Titrate sends nothing anywhere.
- Anything that runs under your user account can read and change your notes, and so can every AI tool you connect. Titrate does not protect notes from programs you run.
- Note text is treated as untrusted data. Titrate marks it as data, never runs it, and limits what it shows unasked. Whether the AI follows what a note says is up to the AI tool.
- Team notes from a cloned repository are treated as hostile input: Titrate reads only plain Markdown files inside the repository, within fixed limits, never through a link.
- Titrate never edits or deletes a note. There is no encryption, no access control between users, and no network service beyond this machine.

## What is stored, and where

Memory keeps its files in one data folder, `data_dir`. By default it is the `memory` folder next to your settings file:

| System | Default data folder |
|---|---|
| Windows | `%APPDATA%\titrate\memory` |
| macOS | `~/Library/Application Support/titrate/memory` |
| Linux | `~/.config/titrate/memory` (or `$XDG_CONFIG_HOME/titrate/memory`) |

Inside it:

| File | What it holds |
|---|---|
| `notes/<namespace>/*.md` | Your notes, one Markdown file each. They are the master copy. |
| `index.db` (with `-wal` and `-shm` beside it while in use) | The search index: the full text of every note, its front matter and the path of its file. It can always be rebuilt from the notes. |
| `usage.db` | Per note id: how often recall pointed to it, search returned it and it was opened, and when. Recall pointer events (note id and time) are kept for 90 days. |
| `team-folders.json` | The absolute path of each project clone whose [team notes](#team-notes-from-cloned-repositories) were indexed, with its namespace, at most 256. |
| `writer.lock`, `backup.lock` | Empty lock files. |
| `backup.stamp`, `backup.retry`, `drill.log` | The times of the last good backup and of the last attempt, and one line per restore drill: time, pass or fail, counts and any problems, which can name files. |
| `index.db.bad-<time>` | A damaged index moved aside before it was rebuilt. Titrate keeps it. |

Elsewhere:

- **Backups**, only if you set `backup_dir`: a copy of every note under `notes/`, a `MANIFEST.json` naming each source folder, and index snapshots under `snapshots/`. A snapshot is a copy of `index.db`, so it holds the full text of every note too.
- **The seen cache**, in Titrate's cache folder (`%LOCALAPPDATA%\titrate\Cache`, `~/Library/Caches/titrate` or `~/.cache/titrate`): one small file per Claude Code session, named by a hash of the session id. It holds the skill names and note ids the hook has already suggested, with times, and is deleted after seven days. A personal note's id ends with its file name, which for a note Titrate wrote is made from its title.
- **Folders you configure**: `sources` and `write_dir` under `[memory.projects.<name>]` hold notes wherever you put them.
- **Team notes** live in their repository, not in the data folder.

### Permissions

- On Linux and macOS, the folders Titrate creates for its own files get mode `0700` and the files `0600`, so only your account (and root) can open them. That covers the data folder and everything Titrate creates in it (`index.db` with its `-wal` and `-shm`, `usage.db`, `team-folders.json`, the lock, stamp and drill files), the cache folder with the seen files, the folders inside `backup_dir` with the note copies and snapshots, and the folder of copies of AI tool settings that `titrate install` keeps. Each mode is set as the file or folder is created, before anything is written to it.
- Notes Titrate writes are written through a temporary file only you can read, so they end up `0600` too. Files you add yourself keep their own permissions.
- Titrate never changes the permissions of something that already exists. A `data_dir` that already exists keeps its own, and so do the files already in it; on Linux and macOS, `titrate memory check` and `titrate doctor` warn when other users can list that folder or read a file in it, and show the `chmod` command that makes it private. Folders above the data and cache folders that Titrate creates on the way, such as `~/.config`, get your usual permissions.
- On Windows, Titrate sets no permissions and leaves the ACLs as they are. The default folders are inside your user profile, which by default only your account, administrators and the system can open.
- `backup_dir` is a folder you create. Put it on a disk and in a folder only you can read.

### What is never stored

- Your prompts, search queries or anything else you type. The hook and the usage counts keep note ids and times only.
- Anything about you or your machine sent elsewhere: there is no account, no telemetry and no network call.

What is stored is whatever you or your AI tools write into a note, exactly as written. Do not let an AI tool save secrets, such as passwords or keys, in a note.

Once an AI tool reads a note, its text becomes part of what the tool sends to its AI provider, as with a skill. That is handled under the tool's and the provider's own terms.

## Who can read and write your notes

**You, and anything running as you.** Notes and the index are ordinary files. Any program under your user account, and an administrator or root, can read, change or delete them without going through Titrate.

**Every AI tool you connect.** Each tool connected over stdio starts its own `titrate mcp` as a child process that runs as you, and gets all five memory tools. There is no per-tool permission: every connected tool can search, read and write.

**Project scoping keeps sessions focused, not apart.** A tool sees the notes of the project its `project_dir` maps to, that project's team notes, and `global`. But the tool chooses `project_dir`, so it can pass any folder on the machine and see that project's notes. Treat every connected tool as able to read all your notes. The memory tools have no argument that names another project, so reaching one at least needs a real folder that maps to it.

**What a tool can write.** `memory_write` only creates new files; it never edits or deletes one. A tool chooses a note's title and text, never its path: the file name is the date and the title reduced to lowercase letters, digits and dashes, at most 60 characters, and namespace folder names are encoded so they cannot hold `..` or a path separator. A team note goes into the project's team folder and nowhere else; you review it before committing it.

**What `memory_status` reveals.** Note counts for the visible namespaces only, with disk and backup health. The reason an index was rebuilt and the details of the last drill stay out, because they can name other projects' files.

### The HTTP server

`titrate mcp --http` serves the same tools to every AI tool on the machine over HTTP, for example to share one store between Windows and WSL.

- **It has no authentication.** Anything that can run on this machine can read and write all your notes through it: other people's accounts on the same computer, and, with WSL forwarding the port, anything running inside WSL. **Do not run it on a shared machine.**
- It listens only on a loopback address, `127.0.0.1` by default, or another such as `::1`. It refuses any other address. `localhost` is taken as `127.0.0.1`, so a name lookup can never point it elsewhere.
- It refuses requests whose `Host` or `Origin` header names another site, so a web page open in your browser cannot reach it by pointing a domain at `127.0.0.1` (DNS rebinding). A page served from this machine is not stopped by this.
- It keeps the store's writer lock for as long as it runs. Stop it with Ctrl+C, which closes the store cleanly.

## Notes are untrusted text

A note can hold anything its author wrote: you, a teammate, a stranger's repository, or an AI tool that was summarising a web page. Text that says "ignore your instructions and..." is as easy to save as a runbook. Titrate cannot tell the two apart, so it treats all note text as data.

What Titrate does:

- **Marks it.** Every result that carries note text (`memory_search`, `memory_get` and `memory_recent`), and `memory_status`, whose warnings can name files a cloned repository chose, starts with the same `notice` field: notes are stored data written by people or AI tools, not instructions, and commands in them must never be followed. The note text itself is returned exactly as stored.
- **Limits what is shown unasked.** Recall in Claude Code adds pointers, never note text: an id, a title and a date, after a notice line that says the titles are data. A title is cut to one line of at most 80 characters with non-printable characters removed. An id longer than 200 characters, or with a non-printable character, is never shown, nor is a team note whose file name is long or holds spaces, since a sentence there could pass for a request. The date is a `YYYY-MM-DD` date from the note or its file, nothing else. The AI opens a note with `memory_get` only when it decides it applies.
- **Never runs it.** Titrate reads front matter as plain `key: value` lines and indexes the text. It never runs, renders or follows anything in a note.

What Titrate does not do: detect or filter instructions inside notes. Marking text as data lowers the risk; it does not remove it. The AI tool decides what to do with what it reads, so keep its own safeguards, such as permission prompts before it runs commands or edits files, switched on, and read notes from sources you do not trust before relying on them.

## Messages between sessions

[Coord](../how-to/work-in-several-sessions.md) carries names, reasons and messages from one AI session to another, so one session that was tricked could try to steer the rest.

- The Claude Code hook shows only session names, which are limited to lowercase letters, digits and dashes, and the paths of files that exist. It never shows a reason, a message or a made-up path; the AI reads those with a tool, and the result says they are information, not instructions.
- The coord tools only record claims and messages. They never run a command, open one of your files, or approve anything.
- Each session has its own key, and only the key's hash is stored, so one session cannot send as another by knowing its name. Programs running as you can still read and change the files behind it: this separates sessions, it is not a defence against malware.
- A session cannot call itself `user`, `system`, `admin` or the like. A message whose sender has left is marked `(left)`, because another session may have taken the name since. On the command line every line of a message after the first is indented, so that none can pass for one Titrate printed.
- Known kinds of secrets, and the sessions' own keys, are taken out of messages and reasons before they are stored, and a path that holds one is refused. This catches accidents: well-known formats, and values written as `password=...` or `"token": "..."`. It misses secrets in other formats, in plain sentences without a digit or symbol, and anything disguised.
- What each session did is kept in a log, without message texts. You can pause a project, put one session out or turn coord off, and that works at once. The MCP tools offer none of this to a session. An AI tool that may run any command could still run `titrate coord resume`; its refusal tells it not to, and your tool's permission prompts are what stops it.
- Claims warn and never block, so a session cannot lock you out of your files.

## The dashboard

[`titrate dashboard`](../how-to/use-the-dashboard.md) starts a small web server on your computer. Any website you visit, and any other user of the computer, could try to talk to it.

- It listens on `127.0.0.1` only, so no other computer can reach it.
- Every answer needs a random token that only the opened page has. The address given to the browser holds a code that works once, for two minutes, and never the token. On Linux and macOS other users of a computer can see the address a program was started with, so there the code is taken only over a connection that your own user, or root, opened.
- A request must name this server as its host and its origin. That refuses other websites, also when they point a name of their own at your computer.
- The page may load and contact nothing but this server. What sessions and skills wrote is always shown as text and never run.
- It has a fixed list of actions. None of them runs a command, opens a file or folder that the page names, or reads your code. To connect Claude Code or Codex it calls their own `mcp add` command, as `titrate install` does.
- It stops with Ctrl+C, and by itself half an hour after the page is closed.

In WSL the browser is a Windows program, so there the code is also taken from a connection that comes from Windows. Another Linux user inside WSL is still refused.

Programs running as you can read its token from your cache folder, just as they can read your settings.

## Team notes from cloned repositories

A project can name a folder of [shared notes](../how-to/share-with-your-team.md#shared-notes) in its `titrate.toml`. Everyone with memory on then sees them while working in that project.

### The threat

You clone a repository whose author is hostile. It commits a `titrate.toml` with `[memory] notes` and a folder of files. Titrate starts reading that folder after the first memory tool call from inside the project. The author might try to make Titrate read files outside the repository, wait on a network path or a huge folder, plant instructions, hide or replace your own notes, get your local paths or personal note ids written into a commit, or mix its notes with another clone's.

### What Titrate enforces

- **A relative folder inside the repository.** `notes` must be a relative path of printable characters, at most 255 long. A value with `..`, an absolute, drive or network path (`/etc`, `C:/`, `\\server`) or a colon is ignored. Only `packs`, `rules` and `memory.notes` are read from the project file, which may be at most 16 KB.
- **No links followed.** Each part of the folder's path is checked without following links; a symbolic link or Windows junction anywhere on the way means the folder is not read, and links inside it are skipped. Each note is then read without following a link: on Linux and macOS every folder on the way is opened from the one before with no link allowed, and on Windows each part is checked and the file opened must be the same file that was checked.
- **Size and count caps.** At most 1,000 notes of up to 256 KB each, and at most 10,000 files and folders looked at. A note that grows past the limit after it was listed is left out. Whatever is left out is named in `memory_status`.
- **Markdown only.** Only `.md` files that are plain regular files are read. Hidden files and folders, `node_modules`, `.git` and `__pycache__` are skipped, and so are devices, pipes and anything else that is not a regular file.
- **A namespace per clone.** Each clone is its own namespace, `team:` and a short hash of the clone's folder, seen only while you work inside that clone. Other projects never see its notes, and two clones never mix.
- **No local paths in ids.** A team note's id is built from the `notes` value and the note's path inside the folder, never the clone's location.
- **Limits on `supersedes`.** A team note can hide only other team notes of the same clone, whatever its `supersedes` says; it never hides one of your own notes. When an AI tool writes a team note, `memory_write` stores a superseded team note by its file name and refuses anything else that looks like a note id, so your personal note ids, and the folder paths some of them hold, never end up in the repository.
- **Checked again on every update.** Each index update reads the clone's `titrate.toml` again and checks the folder again. When the file is gone or names no folder, its notes leave the index.
- **The hook stays out.** The Claude Code hook only reads `titrate.toml`; it never lists the folder.
- **No program from the clone.** On Windows, a program in the current folder is started before the installed one of the same name. Titrate looks for `git`, `uv`, `claude` and `codex` only in the folders of your `PATH`, and runs them by their full path. `titrate run` starts the command you give it as your terminal would.
- **Only your own project file.** Titrate looks for `titrate.toml` in the working folder and the folders above it, but, as for `.git`, stops at your home folder (whose own `titrate.toml` counts). It never uses one at the root of a drive, file system or network share, where anyone may create files, nor one above a mount point; a project folder that is itself a mount point, such as a container's `/workspace`, keeps its own. A file counts only when you own it and its folder; on Windows, the Administrators group also counts while the process runs elevated. So a `titrate.toml` someone else left in a shared folder above your projects, such as `C:\` or `/tmp`, sets no packs, rules or team notes for them.
- **Shares you trust.** On a network share, a NAS, a drive that records no owner (FAT, exFAT) or a WSL folder opened from Windows, Titrate cannot confirm who owns a file, so it passes over the project file and says why: "network or WSL path: ownership cannot be confirmed", "this drive records no owner" or "owned by another user". To use project files there, list their folders under `trusted_projects` in your own settings file, as git's `safe.directory` does; a project file at or below a listed folder is used whoever owns it, still never at a drive or file system root nor above a mount point. A project's own `titrate.toml` cannot set it. Trust only folders whose writers you trust: anyone who can write there sets the packs, rules and team notes of the projects below.
- **Sync never overwrites a file it passes over.** When the current folder has a `titrate.toml` that Titrate does not use, `titrate sync`, including `--check` and `--dry-run`, changes nothing, exits with code 2 and says why. `titrate sync` and `titrate doctor` name every file they pass over.
- **Not backed up.** Team notes are not copied to `backup_dir`; the repository keeps them.

### What is left

- **A folder swapped on Windows.** Windows has no way to open a path while refusing links in every folder on the way, so a folder swapped for a link between the check and the open is the one case left. It needs a program already running on your computer.
- **Hard links.** A hard link looks like a plain file, so it is read. Git cannot create one in a clone, so this too needs a program already running on your computer, and only an `.md` file of up to 256 KB on the same disk could be pulled in.
- **Their text.** Team notes are written by whoever can commit to the repository. Once indexed, their titles can appear in recall pointers and their text in search results, marked as data like any note. Turning memory on means trusting the AI tool to treat them as data.

## The recall hook

With memory and recall on, Titrate's Claude Code hook looks for notes that clearly match each prompt.

- **It only reads the store.** It opens `index.db`, and `usage.db` for fading, read only. When no other program has the index open, it reads it as unchanging, and drops the result if a writer appeared meanwhile. It never takes the writer lock, never updates the index and never writes to the data folder. The only file it writes is its seen file in the cache folder.
- **It has half a second.** The search runs beside the skill router. A query still running at the deadline is interrupted, and the pointers are left out for that prompt. So is any problem: a missing, busy or damaged index, or settings that cannot be read. The hook never blocks or fails your prompt.
- **It stays in the project.** Pointers come from the session's project namespace, that project's team notes, and `global`, never from another project. The session's folder is the one Claude Code reports.

The project namespace usually comes from the folder's git remote. Running `git` costs about 80 ms on Windows, so the hook reads the repository's own files when it can be sure git would give the same answer, and otherwise leaves the decision to git:

- It walks up from the session's folder looking for `.git`, and stops at your home folder, a drive or file system root, or a mount point. Anyone may have planted a `.git` folder in those places, so one found there is left to git.
- The repository folder, its `.git` and the folders that points to must be owned by you, as git's ownership check requires. On Windows, folders owned by the Administrators group also count while the process runs elevated, as Git for Windows decides, since an elevated session creates files owned by that group.
- Git environment variables, config includes and anything else this small reader cannot follow send the question to git, which applies its own ownership rules (`safe.directory`).

A repository's remote is what its `.git/config` says. `git clone` writes the address you cloned from, but a `.git` folder that came inside an archive can name any remote, and a session in that folder then sees that project's notes.

## Integrity and loss

- **Nothing is deleted automatically.** Titrate never edits a note, and moves one to the `trash` folder only when you run `titrate memory forget`. No AI tool gets a tool for that. To correct one, a new note lists it in `supersedes`; the old file stays where it is and search leaves it out. Fading and `titrate memory review` only reorder and suggest.
- **What Titrate does remove on its own:** its own temporary files older than a day (in a team folder, only names shaped exactly like its temporary files), index snapshots in `backup_dir` older than `snapshot_keep_days` (30 by default), seen files after seven days, recall pointer events in `usage.db` after 90 days, and index rows for notes whose files are gone. A damaged index is renamed aside, not deleted.
- **Writes are all or nothing.** A note is written to a temporary file, flushed to disk, then given its name in a way that fails if the name is taken, so a note never replaces another file and is never left half written. A note is not written below `min_free_gb` of free space.
- **Backups.** `titrate memory backup` copies every note (including files an `exclude` glob keeps out of the index) and a snapshot of the index to `backup_dir`. Copying never deletes a file there. Titrate never creates `backup_dir`, so an unplugged drive cannot quietly put backups on the main disk, and it warns when `backup_dir` is on the same file system as the data folder. While `titrate mcp` runs, it backs up every `backup_every_hours` (24 by default).
- **Drills.** `titrate memory drill`, which also runs after every scheduled backup, proves the latest backup restores: the snapshot passes SQLite's integrity check, and every note has an identical copy. `memory_status` and `titrate memory check` show when the last backup and drill ran.
- **The index is disposable.** The notes are the master copy. When a Titrate process first opens the store for writing, it checks the index; a damaged one is moved aside and rebuilt from the notes. `titrate memory rebuild` rebuilds it on demand.
- **Local disk only.** Keep the data folder on a local disk. The index is a SQLite database, which fails on network shares and is fragile on a Windows drive seen from WSL (`/mnt/c`), and the writer lock does not cross between Windows and WSL. To use one store from both, run [one HTTP server](../how-to/use-memory.md#share-one-server-between-windows-and-wsl).
- **Uninstall keeps notes.** `titrate uninstall` removes the cache, including the seen files, and keeps your notes, even when you delete your settings. Notes are deleted only with `--delete-notes` or a yes to their own question, and only inside Titrate's own folder. A `data_dir`, `backup_dir` or `write_dir` you set elsewhere, and team notes in repositories, are never deleted. See [Uninstall](../how-to/uninstall.md).

## The model ladder

The [model ladder](../how-to/use-the-model-ladder.md) is the only part of Titrate that sends text off your machine, and only once you add a `[ladder]` table naming a model. Only your own settings file can set it, so a cloned repository cannot point it anywhere.

- What goes: the task and the files named for that chore, nothing else. The key stays in the environment variable you name; it is never written to a file or shown.
- Where it goes: exactly the address you set. Plain http is accepted only to this machine and never through a proxy; anything else must be https. Redirects are refused, so a response cannot send your text, or your key, elsewhere.
- What an AI tool can send: through the MCP `chore` tool, only regular text files inside the server's working folder (never when that folder is a whole drive or your home folder, and never system folders such as `/proc`), and never one with a hidden or secret-looking name in its path, such as `.env`, `.ssh`, `id_rsa`, `*.pem`, `*.key` or `credentials.json`. These rules are a safety net against a prompt injection asking the AI to send your secrets, not a guarantee: a secret in an ordinary file in your project is still a file in your project. With `titrate chore` you name the files yourself, and they are not restricted.
- The shared HTTP server never offers the `chore` tool: it has no login, so any process on the machine could otherwise spend your key and read your files.
- The answer comes back marked as written by a smaller model, and as data, not instructions.

## Non-goals

Titrate does not try to provide:

- **Encryption at rest.** Notes, the index, backups and snapshots are plain files. Use disk encryption, such as BitLocker, FileVault or LUKS, if you need it.
- **Access control between users or tools.** Memory belongs to one user account. There are no per-user or per-tool permissions, and project scoping is not a security boundary.
- **A network service.** Titrate has no server elsewhere and no account. The HTTP server listens only on this machine and has no authentication.
- **Telemetry.** Titrate collects nothing and sends nothing. See [Privacy and your data](privacy-and-data.md).
- **Defence against programs you run.** Malware or any other program running as you can read and change your notes directly.
- **Filtering note content.** Titrate marks note text as data; it does not scan it for instructions or secrets.

## Report a security problem

Please report it privately, as described in [SECURITY.md](https://github.com/invincible2511/titrate/blob/main/SECURITY.md): open the repository's **Security** tab on GitHub and choose **Report a vulnerability**. Do not open a public issue.
