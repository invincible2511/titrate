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

## Safety

A cloned project is treated as untrusted. Titrate only reads `titrate.toml`, never runs anything from it, ignores keys and names it does not know, and never writes through a link that leads outside the project or to your own settings file. If the file cannot be read, the router acts as if it were not there, and `titrate sync` stops with an error instead of changing anything.
