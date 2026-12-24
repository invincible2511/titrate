# Use memory

Memory keeps your own notes, such as decisions, runbooks, root causes and preferences, as Markdown files on your computer, with a search index beside them. It is off until you turn it on. Notes never leave your machine: there is no account, no server elsewhere and no network call.

Memory began as [knowledge-mcp](https://github.com/invincible2511/knowledge-mcp) and keeps its note format, so you can bring your knowledge-mcp notes along.

In this version you use memory from the command line.

## Turn it on

```bash
titrate memory on
```

```text
Memory is on: 0 notes in ~/.config/titrate/memory.
Notes are Markdown files on this machine; nothing is sent anywhere.
```

This sets `enabled = true` in the `[memory]` table of your [settings file](../reference/configuration.md#memory) and creates the memory folder. `titrate doctor` shows whether memory is on, how many notes it holds and whether its index is healthy.

## Where notes live

By default, in a `memory` folder next to your settings file:

| System | Location |
|---|---|
| Windows | `%APPDATA%\titrate\memory` |
| macOS | `~/Library/Application Support/titrate/memory` |
| Linux | `~/.config/titrate/memory` (or `$XDG_CONFIG_HOME/titrate/memory`) |

Set `data_dir` under `[memory]` to keep them somewhere else, on a local disk: the index is a SQLite database, which fails on network shares and is fragile on a Windows drive seen from WSL (`/mnt/c`). Inside, `notes/` holds one folder per namespace with a Markdown file per note, and `index.db` is the search index. The notes are the master copy: the index can always be rebuilt from them with `titrate memory rebuild`.

Notes are sorted into namespaces: `global` for notes that apply everywhere, and one per project. A project is found from its git remote (for example `github.com/you/app`), or from its folder when it has none. To see which namespace a folder maps to:

```bash
titrate memory where
```

## Import notes from knowledge-mcp

Point `import` at knowledge-mcp's data folder, the one holding `notes/` and `index.db`:

```bash
titrate memory import ~/.local/share/knowledge-mcp
```

```text
Imported from ~/.local/share/knowledge-mcp into ~/.config/titrate/memory
  copied        42
  already here  0
Index: 42 added
```

- Notes are copied, with their folders and modification times. The knowledge-mcp folder is only read, never changed, and knowledge-mcp keeps working as before.
- Running it again copies only notes that are new since: a note already here with the same name and content is counted as already here, never copied twice.
- If a different note already has the same name, yours is kept, the other is not copied, and both are listed.
- A note that replaces another one (`supersedes`) keeps doing so after the move.
- knowledge-mcp's `[projects.<name>]` tables are not copied. A project namespace named after its git remote, such as `github.com/you/app`, works without one. Any other, such as `myapp` or `path:...`, needs its table, or no folder maps to it and search will not find its notes; `import` lists those namespaces. Copy each table from knowledge-mcp's `config.toml` into your settings file as `[memory.projects.<name>]`.
- Only notes inside knowledge-mcp's `notes/` folder are copied. Extra folders you listed as `sources` in its config stay where they are; add them as `sources` under [`[memory.projects.<name>]`](../reference/configuration.md#memory) to search them here too.

On Windows, a knowledge-mcp running in WSL keeps its notes at a path such as `\\wsl$\Ubuntu\home\<you>\.local\share\knowledge-mcp`.

You can also skip the copy and use one store from both: set `data_dir` to knowledge-mcp's data folder. Both use the same file format and lock file, so only one of them writes at a time; keep both on the same system (not one in WSL and one in Windows), because the lock does not cross between them. Their project settings must match too: copy every `[projects.<name>]` table to `[memory.projects.<name>]` with the same `match`, `sources`, `write_dir` and `exclude`, because each program removes from the index the notes its own settings do not cover, and the other then adds them back.

## Read your notes

`titrate memory read` prints one JSON object, for scripts and other programs. It never changes a note. It first brings the index up to date with notes you added or edited by hand, unless another program is using the store, in which case it reads the index as it stands.

```bash
titrate memory read meta                      # counts per namespace and type
titrate memory read list --limit 20           # newest first, with paging
titrate memory read search --q "kafka lag"    # best matches with snippets
titrate memory read get --id "<id from list or search>"
```

Search ranks notes with a one-line `description` in their front matter a little higher, because those were written to be found.

## Check and back up

```bash
titrate memory check     # integrity, counts and free space
titrate memory backup    # copy every note and a snapshot of the index to backup_dir
titrate memory drill     # prove the latest backup restores
```

`backup` needs `backup_dir` under `[memory]`, a folder you create once, ideally on another disk. Titrate never creates it, so an unplugged drive cannot quietly put your backups on the main disk.

## Turn it off

```bash
titrate memory off
```

Your notes stay where they are; `titrate memory on` brings them back. `titrate uninstall` keeps them too, even when you delete your settings; see [Uninstall](uninstall.md).
