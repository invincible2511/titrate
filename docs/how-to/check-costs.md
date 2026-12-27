---
description: "See how many tokens Titrate's skills, agents and memory tools add to every AI session with titrate doctor, and set a budget of your own."
---

# Check your token costs

`titrate doctor` is the Indicator. Like the indicator in a titration, it shows the moment you are spending too much.

```bash
titrate doctor
```

```text
Titrate {{ version }}: 120 skills in ~/...

Token cost
  list every skill up front    ~13,514 tokens
  router hook (standing)       ~0 tokens
  router hook (per hint)       ~40 tokens
  compaction hook (each)       ~205 tokens
  agents, all (standing)       ~1,435 tokens
  MCP tools (standing)         ~292 tokens

AI tools found
  Claude Code     (command and settings)
  VS Code         (command and settings)

Titrate connected
  Claude Code hook

Memory: off (turn it on with: titrate memory on)
Router cache: 269 KB in ~/...
```

It only reads; it never changes anything. Token figures are estimates at about four characters per token.

## Set your own budget

```bash
titrate doctor --budget 500
```

`doctor` compares your budget with Titrate's standing cost per session, which is the MCP tools' definitions plus the list of [agents](use-agents.md) you installed, for the tool with the most (the router hook has no standing cost). If that is over your budget, it says so and exits with code 1, so you can use it in scripts. When the MCP extra is not installed there is nothing to count, and it says so. Nothing is enforced on you; the budget is yours to choose.

## For scripts

```bash
titrate doctor --json
```
