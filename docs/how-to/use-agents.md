---
title: "Add subagents to Claude Code and OpenCode"
description: "Add 21 ready-made subagents to Claude Code and OpenCode, such as a code reviewer, a codebase scout, a debugger and a load tester."
---

# Use agents

An agent is a specialist your AI coding tool hands a self-contained task to, such as reviewing a diff, finding where something lives in a codebase or running a load test. It works in its own context and returns a short report, so long logs and file dumps stay out of your main conversation.

Titrate ships 21 agents from [ai-skills-library](https://github.com/invincible2511/ai-skills-library/tree/main/agents) and adds them to Claude Code and OpenCode, the tools that support them.

## Add them

```bash
titrate install --agents                               # all of them
titrate install --agents code-reviewer,debugger        # only these
titrate install --no-hook --no-mcp --agents            # agents only, nothing else
```

Like every `titrate install`, the first two also add the router hook and MCP tools; the last adds only the agents.

The guided setup offers them too, unticked, and the [dashboard](use-the-dashboard.md#settings-what-it-costs) has a switch for all of them. Titrate writes one file per agent into `~/.claude/agents/` for Claude Code (or the `agents` folder in `CLAUDE_CONFIG_DIR`) and `~/.config/opencode/agents/` for OpenCode, in each tool's own format, and gives each agent only the tools it needs: a reviewer can read, search and run commands but has no editing tool. The browser tester needs a browser automation MCP server, so in Claude Code it gets all your tools.

Start a new session afterwards. Your AI tool then hands work to an agent when a task fits its description, or you can ask for one by name: "use the codebase-scout agent to find where sessions are stored".

## What they cost

Your AI tool lists each installed agent's name and description at the start of every session, so it can choose one. All 21 cost about 1,400 tokens a session, about 70 each; `titrate doctor` shows the exact figure. If that is more than you want, install only the agents you use.

## The agents

| Agent | Use it to |
|---|---|
| api-designer | design an API contract before building it |
| backend-engineer | build or fix server-side code |
| browser-tester | click through a web app in a real browser (needs a browser automation tool) |
| code-reviewer | review a diff for bugs and missing tests |
| codebase-scout | find where something lives and how it works |
| comment-cleaner | trim the comments a change added |
| data-engineer | build or fix data pipelines |
| db-performance | find out why a query is slow |
| debugger | find the root cause of a failure and fix it |
| deployment-engineer | write containers, pipelines and infrastructure code |
| diagram-builder | draw an architecture or flow diagram |
| frontend-engineer | build web UI in your project's framework |
| frontend-reviewer | review UI code for accessibility and polish |
| load-tester | write and run load tests |
| mcp-developer | build or fix an MCP server |
| migration-planner | plan a zero-downtime migration |
| observability-engineer | add logging, metrics and tracing |
| search-ops | set up or tune Elasticsearch or OpenSearch |
| security-scanner | scan for vulnerabilities |
| system-designer | design a system and record the decision |
| test-engineer | run, fix and write tests |

Each agent's own file says exactly what it does, how and what it returns. Every agent has example requests that should go to it and near misses that should not, and a test checks that each description and its examples pick the right agent.

## Your own agents stay yours

Titrate never overwrites an agent file it did not write. If you already have an agent with the same name, in any file, it is skipped and named in the install output. If you edit one Titrate added, later installs leave your version alone, and `titrate uninstall` keeps it. Unchanged files are updated when a new release improves them, and removed on uninstall.
