---
title: "Uninstall Titrate"
description: "Remove Titrate from your computer and your AI tools with one command, and choose whether to keep or delete your settings and data."
---

# Uninstall

```bash
titrate uninstall
```

Titrate asks what to do with your data:

```text
What about your settings and data (chosen packs, connections)?
  > Keep my data, remove Titrate only
    Delete my settings and data
```

**Keep my data** removes Titrate's hook and MCP entries and the agent files it added from every tool it changed, deletes its cache, and leaves your settings in place. An agent file you edited after Titrate added it is kept, and so are the skills and agents you wrote yourself, even when you delete your data. If you install Titrate again, it picks them up.

**Delete my settings and data** also removes your Titrate settings. It asks you to confirm, because there is no copy anywhere else to recover from.

Your [memory](use-memory.md) notes are never deleted with your settings. If you have notes in Titrate's own folder, uninstall asks about them separately, showing how many there are, and keeps them unless you say yes. Otherwise it ends with a line such as `Kept your 42 notes in ~/.config/titrate/memory`, so you know where they are. Notes in a `data_dir` outside Titrate's folder are never deleted; delete that folder yourself if you no longer want them.

Only Titrate's own entries are removed. Anything else in your tools' settings, including changes you made after installing Titrate, stays as it is. Uninstall prints one line per entry it handled. Titrate's record of its changes and the backups it took are deleted once every entry is gone.

If an entry cannot be removed, for example because you added comments to that settings file, uninstall says which file, keeps its record of that entry and does not delete your data yet. Fix the file and run `titrate uninstall` again to finish.

## Without questions

```bash
titrate uninstall --keep-data
titrate uninstall --delete-data --yes                  # keeps your notes
titrate uninstall --delete-data --delete-notes --yes   # also deletes the notes in Titrate's folder
```

If a note cannot be deleted, uninstall says how many files were left and names one.

## Remove the command

Uninstall removes Titrate from your tools, and its last line shows how to remove the `titrate` command itself. Do that second, so that no AI tool is left calling a command that is gone. With uv it is:

```bash
uv tool uninstall titrate-ai
```
