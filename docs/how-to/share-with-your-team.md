---
description: "Commit one titrate.toml file and everyone on the project gets the same AI skill packs, team notes and instruction files with titrate sync."
---

# Share a setup with your team

A `titrate.toml` file at the root of a project gives everyone who works on it the same Titrate setup. Commit it, and each person's router hook, MCP tools and `titrate route` use the project's packs while they work there. It can also keep a short note in the instruction files that other AI tools read, so tools without the Claude Code hook still reach for skills.

## Create the file

From the project's root folder:

```bash
titrate sync --packs software-developer,qa-tester --rules agents,cursor
```

```text
titrate.toml: added
AGENTS.md: added
.cursor/rules/titrate.mdc: added
```

This writes `titrate.toml` and applies it:

```toml
# Titrate project setup, shared by everyone who works here. Apply it with: titrate sync
packs = ["software-developer", "qa-tester"]
rules = ["agents", "cursor"]
```

Both keys are optional. Pack names come from `titrate list`. Then commit `titrate.toml` and the instruction files it wrote.

## What the packs do

While you work inside the project, Burette suggests skills only from the project's packs. Outside it, your own choice applies again. The order is:

1. the packs in the project's `titrate.toml`;
2. the packs in your own [settings file](../reference/configuration.md);
3. every skill.

To drop the project's packs, run `titrate sync --packs all`. That removes the key, so each person's own choice applies again: their settings file's packs, or every skill.

## What the rules do

Each rule keeps a short note in one instruction file:

| Rule | File | Read by |
|---|---|---|
| `agents` | `AGENTS.md` | Codex, OpenCode, Cursor, GitHub Copilot agent mode and others |
| `cursor` | `.cursor/rules/titrate.mdc` | Cursor |
| `gemini` | `GEMINI.md` | Gemini CLI |
| `copilot` | `.github/copilot-instructions.md` | GitHub Copilot |

The note says:

```markdown
<!-- titrate:start -->
## Skills

This project uses Titrate skills. When a task may match one, call the `find_skill` MCP tool, or run `titrate route "<the task>"`, and read the skill it names before you start. Skip this for quick questions.
<!-- titrate:end -->
```

It costs about 65 tokens in every session of a tool that reads the file. Titrate only changes the text between the two markers and leaves the rest of the file exactly as it was. It adds the note at the end of a file that has none, and when you drop a rule it takes the note out again. A file Titrate created is deleted then; a file that was there before, even an empty one, is kept. `.cursor/rules/titrate.mdc` is Titrate's whole file; it is only deleted while it still holds Titrate's text, so a file of your own with that name stays.

When one instruction file is a link to another, for example `GEMINI.md` to `AGENTS.md`, the two are treated as one file that gets the note if either rule asks for it.

To remove every note, run `titrate sync --rules none`.

## Keep it in sync

After someone edits `titrate.toml`, or after upgrading Titrate, run:

```bash
titrate sync
```

It prints one line per file: added, updated, removed or unchanged. Add `--dry-run` to see the plan without changing anything. If any file cannot be changed safely, for example a start marker without its end marker, sync marks it skipped and changes nothing at all until you fix it.

In CI, check that the committed files match:

```bash
titrate sync --check
```

It changes nothing and exits 1 when a file is out of date. `titrate doctor` also shows the project's file, packs and rules, and whether the instruction files are in sync.

## Projects on a share or in WSL

Titrate uses a `titrate.toml` only when you own it and its folder, so one that someone else left in a shared folder above your projects cannot change them. It also never uses one at the root of a drive or share, or above a mount point. On a network share, a NAS, a drive that records no owner (FAT, exFAT) or a WSL folder opened from Windows, it cannot confirm the owner, so `titrate sync` and `titrate doctor` say they are not using the file, and why. `titrate sync` then changes nothing and exits 2, so it never writes over that file.

To use project files there, list their folders in your own [settings file](../reference/configuration.md#the-settings-file), not in the project's:

```toml
trusted_projects = ["//nas/team", "\\\\wsl.localhost\\Ubuntu\\home\\me\\work"]
```

A project file in a listed folder or below it is then used whoever owns it, as git's `safe.directory` does. List only folders whose writers you trust.

## Shared notes

A team can keep notes, such as decisions, runbooks and conventions, as Markdown files in the repository. Everyone who has [memory](use-memory.md) on then finds them while working in the project: in `memory_search`, `memory_get` and `memory_recent`, and in recall in Claude Code. There is no server and no account; the repository is the shared copy. Teammates with memory off see nothing and pay nothing, so each person who wants the notes turns memory on with `titrate memory on`.

### Set it up

Name the folder in the project's `titrate.toml`:

```toml
[memory]
notes = "docs/notes"
```

Then commit `titrate.toml` and the folder. The folder may not exist yet; the first note written to it creates it.

### What is read

- Every `.md` file in the folder and its subfolders, except hidden files and folders and `node_modules`. Other files are ignored. A note's `title`, `description`, `tags` and `type` work as in any note; `supersedes` works within the team notes only (see below).
- The notes form their own namespace, seen only while you work inside the project's folder. Other projects never see them.
- Titrate learns of the folder from the first memory tool call made from inside the project, by any of your AI tools, and indexes the notes before answering it. Recall in Claude Code shows them from then on. Titrate keeps a list of the team folders it has seen in its memory folder (`team-folders.json`), so every later index refresh picks up edits and pulls, whichever AI tool or command runs it. Any `exclude` globs you set for the project apply to the team notes too.
- For a project on a network share or in a WSL folder opened from Windows, Titrate may not be able to confirm who owns `titrate.toml`. It then passes over the file and reads none of the project's team notes until you add the folder to `trusted_projects` (see [Projects on a share or in WSL](#projects-on-a-share-or-in-wsl)).
- If `titrate.toml` cannot be read for a moment, for example while a virus scanner holds it or a network share is offline, the team notes already indexed stay as they are. They are dropped when `titrate.toml` is gone or no longer names a folder, or when the project's folder is gone; the next memory tool call from the project picks them up again.
- They are not copied to `backup_dir`: the repository keeps them.

### Team note ids

Each clone of a project is its own team namespace: `team:` followed by a short hash of the clone's folder, such as `team:3f9a1c0b7e22`. So two clones, for example on different branches, never mix their notes. A note's id adds a key made from the `notes` value and the note's path inside the folder. Ids hold no local path and stay short however deep the folder is, so recall in Claude Code shows them. They differ between clones, which is why committed notes never hold an id: to replace a note, a team note names it by file name, which is the same in every clone (see below).

### Write a team note

Ask your AI tool to save a note for the team. It calls `memory_write` with `team=true`, which writes the note into the folder with the same front matter as any other note. Review the file, then commit it like any other change. If the project names no folder, `memory_write` returns an error saying how to add one. No `titrate` command writes notes; you can also add a Markdown file by hand.

To replace a team note, write a new one that lists the old note's id in `supersedes`. `memory_write` stores that as the old note's file name, so the old note is hidden in every clone. It refuses anything else that looks like a note id, however it is padded with spaces or line breaks, so the id of one of your own notes, and the folder path some ids hold, never end up in the repository. In the other direction, a team note can only hide other team notes of the same project: whatever its `supersedes` says, it never hides your own notes.

### Safety rules

The folder comes from a cloned repository, so it is treated as untrusted:

- `notes` must be a relative folder inside the project. A value with `..`, an absolute or drive path (`/etc`, `C:/`, `\\server`) or a colon is ignored.
- Titrate never follows a link. A folder reached through a symbolic link or a Windows junction is not read, and links inside it are skipped.
- At most 1,000 notes of up to 256 KB each are read, and at most 10,000 files and folders are looked at. Notes beyond those limits are left out, with a warning in `memory_status`.
- A note is read only from a plain file: one replaced by a link, or grown past the limit, after the folder was listed is left out. On Linux and macOS every folder on the way is opened without following a link. Windows has no such open, so each part of the path is checked first and the file opened must be the one checked; a folder swapped for a link between those two steps, by a program already running on your computer, is the one case left.
- As with every note, tools get their text marked as stored data, never as instructions. `memory_status` is marked the same way, since its warnings can name files the repository chose.
- The Claude Code hook only reads `titrate.toml`; it never lists the folder.

For the threat these rules answer and the risks that remain, see [Memory security model](../concepts/security-model.md#team-notes-from-cloned-repositories).

`titrate sync` and `titrate sync --check` name a `notes` value they ignore, and change nothing for it. `titrate doctor` shows the folder and how many team notes it holds while memory is on.

knowledge-mcp does not read team folders. If it shares your store and updates the index, team notes drop out until Titrate next updates the index.

## Safety

A cloned project is treated as untrusted. Titrate only reads `titrate.toml`, never runs anything from it, ignores keys and names it does not know, and never writes through a link that leads outside the project or to your own settings file. If the file cannot be read, the router acts as if it were not there, and `titrate sync` stops with an error instead of changing anything.
