---
title: "Keep AI sessions from overloading your computer"
description: "Several AI coding sessions can use up your computer's memory at once. The gate holds heavy builds and tests back until there is room for them."
---

# Keep heavy commands from overloading your machine

One AI session running a big build is fine. Three at once can use up the memory, and then the whole computer slows to a crawl or programs start to die. The gate holds a heavy command back until there is room. It is off until you turn it on.

## Turn it on

```bash
titrate install --gate --no-mcp --no-hook    # leave out the --no flags to add the rest too
```

Start new Claude Code sessions afterwards. `titrate gate off` lets everything through again, and `titrate gate on` turns it back on.

## What it does

Every shell command Claude Code runs passes the gate, whatever it is. There is no list of heavy tools to keep up to date: the gate looks at how much memory is free now, and learns how long each command usually takes. It holds a command back in two cases:

- **Memory is nearly gone.** Only quick commands may start: everyday ones such as `ls` and `git status`, and those that were quick before.
- **The command is known to be heavy**, taking 20 seconds or more, and enough heavy ones run already. That is up to 3 on a computer with 12 processors and 32 GB of memory, and only 1 while memory is short or the processors are busy.

A command held back waits up to 20 seconds for room. If there is none, Claude is told why, and to go on with other work or try again in about a minute. After three refusals in a row, you are asked whether to run it anyway. When nobody is there to answer, as in `claude -p`, it is let through after three more.

The gate never stops a command that is already running, and if anything goes wrong in the gate itself, the command starts. A new command counts as neither quick nor heavy until it has run, so the gate gets better over the first day.

## Any other tool, or by hand

`titrate run` waits for room, then runs a command at low priority and passes on its exit code. It counts together with the commands from Claude Code, and works whether the gate is on or off:

```bash
titrate run -- npm test
titrate run --wait 30 -- ./gradlew build
```

If there is still no room after 10 minutes (1 minute inside Claude Code, which ends slow commands itself), or the minutes you pass to `--wait`, the command starts anyway, unless memory is nearly gone: then it exits with 75, which means "try again later". For AI tools without the hook, ask for it in your project's instructions file, for example: "Run builds and test suites with `titrate run --`."

## See what it sees

```bash
titrate gate
```

```text
Gate: on, memory tight (5.4 of 39.7 GB free), 1 of at most 3 heavy commands running
```

`titrate doctor` shows the same line. To set the number of heavy commands yourself, add it to your [settings](../reference/configuration.md):

```toml
[gate]
enabled = true
heavy = 2
```

## Good to know

- Each shell command waits for the gate's check first, usually under a second. It adds no tokens unless a command is held back.
- It is a safety net, not a guarantee: one command alone can still use more memory than the machine has, and programs you start yourself are only seen through the memory they use.
- Claude Code does not say when a background command ends, or that you refused one. An unknown background command counts as heavy for five minutes, though not against its own session, and a refused one counts until its timeout, usually two minutes.
- On Windows, `titrate run` cannot pass an argument with a `"` or a `%` to a batch file such as `npm.cmd`. It says so and starts nothing.
- Windows and WSL are two machines to the gate, each with its own memory. On Windows, set a `memory` limit for WSL in [`.wslconfig`](https://learn.microsoft.com/windows/wsl/wsl-config) so that it cannot take everything.
- On Linux, a service such as `systemd-oomd` or `earlyoom` is a good last line of defence, because it can stop a program that is already running.
- The gate keeps times and hashes of commands in a `gate` folder next to your settings, never the commands themselves.
