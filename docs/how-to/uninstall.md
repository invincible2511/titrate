# Uninstall

```bash
titrate uninstall
```

Titrate asks one question:

```text
What about your data (settings, chosen packs)?
  1) Keep my data, remove Titrate only (default)
  2) Delete everything
```

**Keep my data** removes Titrate's hook and MCP entries from every tool it changed, deletes its cache, and leaves your settings in place. If you install Titrate again, it picks them up.

**Delete everything** also removes your Titrate settings. It asks you to confirm, because there is no copy anywhere else to recover from.

Only Titrate's own entries are removed. Anything else in your tools' settings, including changes you made after installing Titrate, stays as it is. Uninstall prints one line per entry it handled. Titrate's record of its changes and the backups it took are deleted once every entry is gone.

If an entry cannot be removed, for example because you added comments to that settings file, uninstall says which file, keeps its record of that entry and does not delete your data yet. Fix the file and run `titrate uninstall` again to finish.

## Without questions

```bash
titrate uninstall --keep-data
titrate uninstall --delete-data --yes
```

## Remove the command

Uninstall removes Titrate from your tools. To remove the `titrate` command itself:

```bash
uv tool uninstall titrate-ai
```
