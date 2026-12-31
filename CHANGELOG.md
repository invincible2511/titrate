# Changelog

Notable changes to Titrate. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- Setup speaks plain words: one line for each AI tool instead of eight with hook names, long lines that break between words, and at the end something to try. The one-line installer no longer lists 35 Python packages.

### Fixed

- After the one-line install, `titrate` was not found in the same terminal and nothing clear said why. The installer now ends with that, and puts the command on your PATH by itself when needed.
- On Windows the one-line installer could stop with "The uv installer failed" in a terminal that was opened from PowerShell 7, such as the one in VS Code after `code .`.
- Without an AI tool on the computer, setup said "Done. Restart your AI tools", and `titrate` started the same setup every time. It now says what is missing, and offers the setup again once there is a tool to connect.
- `titrate uninstall --delete-data` no longer keeps an empty notes folder and reports "Kept your 0 notes".
- The guides named `pip install titrate-ai`, which macOS and newer Linux systems refuse. They now name pipx, and say what the message means.

## [0.12.0] - 2026-12-31

### Added

- Nine more skills, 129 in all, from version 0.6.0 of the library: two new packs, office administrator and data analyst, and a skill for service level objectives. See [Choose packs](https://invincible2511.github.io/titrate/how-to/choose-packs/).
- The dashboard has a Notes page: search, read, correct, add and forget what your AI tools remember, and bring back an earlier version. See [Use the dashboard](https://invincible2511.github.io/titrate/how-to/use-the-dashboard/#notes-what-your-ai-tools-remember).
- Erase a session in the dashboard, as `titrate coord purge` does in a terminal: its messages, log lines and hint history go, your notes stay. See [Use the dashboard](https://invincible2511.github.io/titrate/how-to/use-the-dashboard/#sessions-who-is-at-work).
- Switches for the hints in Claude Code and for the specialist agents, on the Settings page of the dashboard. See [Use the dashboard](https://invincible2511.github.io/titrate/how-to/use-the-dashboard/#settings-what-it-costs).

### Changed

- More short requests are shown the right skill: 69.0% instead of 64.3% on requests kept aside for testing. American and British spelling count as the same word, and 23 skills got more examples in everyday words. The price: 10 of 493 messages that need no skill now get a line, instead of 6.
- A smaller package: the dashboard and the second brain's notes window share one server, typeface and set of controls.
- From this version on, `titrate dashboard` replaces a dashboard that an older version left open. For this update, close an open one yourself.

### Fixed

- No skill hint on messages that no person wrote, such as the report of a finished background task or another agent's message.
- On an overloaded computer a message no longer waits up to 10 seconds for Titrate's hooks in Claude Code: after 6 seconds they end by themselves and the message goes on.
- In the dashboard, a long session name no longer hides the file name beside it, and the log shows names in full.

## [0.11.0] - 2026-12-29

### Added

- AI sessions go by their title instead of a name such as claude-8fdf: the title you gave with `/rename`, or the one Claude Code chose. Others go by their tool and when they started. You see it in the dashboard and in `titrate coord status` and `log`, and `coord stop` and `purge` accept it. Titles are never passed on to another session. See [Work in several sessions](https://invincible2511.github.io/titrate/how-to/work-in-several-sessions/#see-what-happened-pause-or-stop).
- `titrate` on its own opens a home screen once it is set up: what is connected and switched on, and a menu. See [Get started](https://invincible2511.github.io/titrate/get-started/).
- `titrate update` updates Titrate however you installed it, and says so when an update did not finish. On Windows it works while your AI tools are open. See [Keep it up to date](https://invincible2511.github.io/titrate/get-started/#5-keep-it-up-to-date).
- Setup starts with one question: Recommended, or let me choose. For scripts there is `titrate install --recommended`. See [Get started](https://invincible2511.github.io/titrate/get-started/).
- The dashboard can disconnect an AI tool, and connecting Claude Code there adds its hooks too. Connect it again and the hooks and agents you had chosen come back. See [Use the dashboard](https://invincible2511.github.io/titrate/how-to/use-the-dashboard/).

### Changed

- Clearer names: `titrate dashboard` (was `ui`) and `titrate find` (was `route`). The old names keep working. In the dashboard, Bench is now Sessions, and the gate is called overload protection.
- `titrate --help` shows the commands in groups, and what a person reads in a terminal has colour. Piped output has none, and `NO_COLOR` turns it off.
- The setup questions no longer need a library, which took longer to load than the rest of Titrate. (An earlier text here said three packages fewer to install. That was wrong: the second brain still brings them.)
- `titrate uninstall` ends with the command that removes the program itself.

### Fixed

- In the dashboard, choosing a project while on Skills or Settings seemed to do nothing. It now opens that project's sessions.

## [0.10.0] - 2026-12-29

### Added

- Short, everyday requests now get help too. When no skill stands out, one line may name up to three possible ones, and your AI tool decides whether one fits. Clear hints work as before. See [How Burette picks a skill](https://invincible2511.github.io/titrate/concepts/how-burette-works/#when-it-is-unsure).
- `titrate coord purge` puts a session out and erases what Titrate kept about it: messages, log lines and hint history. Your notes stay. See [Work in several sessions](https://invincible2511.github.io/titrate/how-to/work-in-several-sessions/#see-what-happened-pause-or-stop).
- `titrate coord status --json` for scripts and editor extensions. See [Work in several sessions](https://invincible2511.github.io/titrate/how-to/work-in-several-sessions/#see-what-happened-pause-or-stop).

### Changed

- The Claude Code hook adds about half as much waiting to each message as before, or about 40% less with memory on, and setup prepares the skill index, so the first message no longer waits for it.
- Text pasted with a request, such as code, a log or an email, no longer hides the right skill or brings up a wrong one. Notes on the same line as the request bring up a wrong one far less often: 17 of 103 test messages did, against 60 before. See [How accuracy is measured](https://invincible2511.github.io/titrate/concepts/accuracy/).
- `titrate doctor` measures what a hint costs from the real lines: about 90 tokens, not the 40 we had estimated.
- `titrate route` and the dashboard show possible skills when none stands out. In `--json` output these carry `"possible": true`.

### Fixed

- On a very busy computer the guard for heavy commands could let a waiting command start although it had just seen that there was no room.
- A held back command that you let through once in the dashboard could stay held back when the computer's clock was corrected at that moment.

## [0.9.0] - 2026-12-28

### Added

- Save a note from the terminal with `titrate memory add`, and take one out with `titrate memory forget`, which can put it back. See [Save, link and forget notes yourself](https://invincible2511.github.io/titrate/how-to/use-memory/#save-link-and-forget-notes-yourself).
- Links between notes with `[[title]]`, and a check that stops the same note from being saved twice. See [Save, link and forget notes yourself](https://invincible2511.github.io/titrate/how-to/use-memory/#save-link-and-forget-notes-yourself).
- The guided setup offers memory, ticked by default, and `titrate install --memory` turns it on in scripts. See [Use memory](https://invincible2511.github.io/titrate/how-to/use-memory/).

### Changed

- The memory is now the [Titrate Second Brain](https://invincible2511.github.io/titrate-second-brain/) package, which comes with Titrate and also works on its own. Your notes, settings and `titrate memory` commands stay as they are.
- "Remember that ..." in Claude Code now saves to your notes, which all your AI tools share, rather than to Claude Code's own memory.
- Memory tools called without a project folder read the notes of the project the AI tool works in.
- The MCP server is part of every install. `titrate-ai[mcp]` keeps working and installs the same.
- The Claude Code hook answers faster, and recall has half a second instead of 150 ms, so a busy computer drops fewer pointers.

### Security

- On Windows, claiming a file for coordination or handing one to your cheaper model no longer looks at a path on another computer, and a `.git` file that points to one is not followed unless its folder is in `trusted_projects`. Looking there could send your sign-in.
- A project's `titrate.toml` that is a link is passed over, and `titrate doctor` says why.
- On Linux and macOS, a settings file first made by a command such as `titrate coord on` is readable by you only.

### Fixed

- `titrate install` updates every Titrate hook and the Claude Code entry when the `titrate` command has moved, instead of leaving the old path. If Claude Code refuses the new entry, the old one is put back.
- `titrate doctor` no longer counts a hook of the second brain as Titrate's own.
- Uninstall counts forgotten notes too when it says how many notes it would delete.
- The setup finds an installed `titrate` when `uvx` or `npx` puts a temporary copy in front of it.
- The Windows install script works for user names with letters outside the console's code page, and no longer waits for answers when nobody can give them.

## [0.8.1] - 2026-12-27

### Security

- On Windows, Titrate no longer starts a program from the current folder in place of an installed one. Windows looks in the current folder first, so a cloned repository that held a `git.exe`, `claude.exe`, `codex.exe`, `uvx.exe` or `titrate.exe` could get it run, by the memory tools, `titrate install`, the npm launcher or the hook that runs before Claude Code compacts a session. Programs are now looked for only in the folders of `PATH`. If you ran `titrate install` inside a repository you do not trust, run it again after updating.
- On Windows, the memory and coord tools refuse a `project_dir` on another computer (`\\server\share`) unless it is in `trusted_projects`, since looking there can send your sign-in.
- A `titrate.toml` made to be slow to read no longer holds up the memory tools; the file may now be at most 16 KB.
- `titrate doctor` and `titrate memory review` no longer pass on terminal escape codes from file names, settings keys or note titles.
- On Linux and macOS, the temporary copy made while a settings file is rewritten is readable by you only.

### Changed

- The website no longer asks GitHub for the number of stars, and the [privacy policy](https://invincible2511.github.io/titrate/project/privacy-policy/) says so.

## [0.8.0] - 2026-12-27

### Added

- The dashboard: `titrate ui` opens a window that shows the AI sessions at work in each project, the files they hold and the messages they leave, live. When two sessions want one file, or the gate keeps holding a command back, you decide with one click. It also shows which skill a request would load, has an editor for your own skills and agents that tries a skill before you save it, and shows what each feature costs in tokens next to its switch. It runs on your computer only, asks no other site for anything, works by keyboard and on small screens, in light and dark, and needs nothing more to install. See [Use the dashboard](https://invincible2511.github.io/titrate/how-to/use-the-dashboard/).
- `titrate coord log` also shows when a session wanted a file that another one held. See [Work in several sessions](https://invincible2511.github.io/titrate/how-to/work-in-several-sessions/).
- The gate, off until you turn it on with `titrate install --gate`: every shell command Claude Code runs is held back while this machine is nearly out of memory, and heavy ones while enough others run, so that several sessions cannot bring the computer down together. It keeps no list of heavy tools: it reads the memory of Windows, macOS, Linux and WSL and learns how long each command takes. It never stops a running command. `titrate run -- <command>` does the same for any other tool, and `titrate gate` shows what it sees. See [Keep heavy commands from overloading your machine](https://invincible2511.github.io/titrate/how-to/protect-your-machine/).
- Coord, off until you turn it on: AI sessions working in one project can see each other, claim files and folders for a while, leave messages and hand work over. Claims warn and never block, they run out by themselves, and everything stays in one file on your machine. `titrate install --coord` makes it automatic in Claude Code: files are claimed as they are edited, and a session is told when another one holds the file it is about to change, at no token cost while you run one session. `titrate coord on` offers five MCP tools to any AI tool, `titrate coord` does the same from a terminal, and doctor shows who is at work. Messages are marked as information rather than instructions, known kinds of secrets are taken out before they are stored, and you can see a log of what each session did, pause a project or stop one session. See [Work in several sessions](https://invincible2511.github.io/titrate/how-to/work-in-several-sessions/).
- New pages in the documentation: a [five minute tutorial](https://invincible2511.github.io/titrate/tutorial/), [how Titrate works](https://invincible2511.github.io/titrate/concepts/how-it-works/) in one picture, [how it compares](https://invincible2511.github.io/titrate/comparison/) and when you do not need it, [troubleshooting](https://invincible2511.github.io/titrate/how-to/troubleshooting/) and [questions](https://invincible2511.github.io/titrate/faq/).

### Fixed

- On Windows, saving the settings no longer fails when another program reads the file at that moment.
- Changing the packs keeps the comments on that line of `titrate.toml`.

## [0.7.0] - 2026-12-26

### Added

- The model ladder, off until you add a `[ladder]` table to your settings: `titrate chore "<task>" --file <path>`, and a `chore` MCP tool, hand simple tasks about files to a cheaper model through any OpenAI-compatible API, local or hosted, so your main model does not have to read them. Keys stay in environment variables, plain http is accepted only for a model on this machine, and redirects are never followed. Doctor counts the chores and the file text your main model did not read, and `tools/eval_ladder.py` checks a model on ten chores (a free OpenRouter model got all ten right). See [Use the model ladder](https://invincible2511.github.io/titrate/how-to/use-the-model-ladder/).
- Your own skills and agents: `titrate new skill <name> "<description>"` and `titrate new agent <name> "<description>"` start one from a template in a folder that updates never touch and uninstall never deletes. Your skills join every pack choice, the router hook and the MCP tools as soon as you save them, and learn from a `triggers.yml` of example requests; your agents install with `titrate install --agents`. `titrate doctor` names any it leaves out and why. See [Write your own skills and agents](https://invincible2511.github.io/titrate/how-to/write-your-own/).
- Three skills: delivering-a-change (takes a ticket or bug to tested code and stops before committing), shipping-a-pull-request (turns a finished change into focused commits and a pull request, only when asked) and editing-out-ai-writing-patterns (a last pass so AI-assisted text reads as the writer's own). See [the skills](https://invincible2511.github.io/ai-skills-library/).
- 17 more skills. Two new packs from the O*NET task lists: paralegal and legal assistant (deposition digests, case chronologies, client status letters, document indexes, always for the supervising lawyer to decide) and HR and recruiting (job descriptions, structured interview guides, onboarding plans, policy answers drawn only from the policy text). Nine curated skills from [ECC](https://github.com/affaan-m/ECC): database migrations, TypeScript, Go, Rust, error handling, accessibility, SEO, quality non-conformance and inventory demand planning. The library now has 120 skills; listing all of them up front would cost about 13,500 tokens, while Titrate's standing cost is unchanged. See [the skills](https://invincible2511.github.io/ai-skills-library/).
- 21 agents for Claude Code and OpenCode, opt-in with `titrate install --agents` or in the guided setup: specialists such as a code reviewer, a codebase scout and a debugger that work in their own context and return a short report. Each gets only the tools it needs, and a test checks every agent's description picks it for its own example requests. Titrate never overwrites or deletes an agent file you wrote or changed. All 21 cost about 1,400 tokens a session; install only some with `--agents code-reviewer,debugger`. See [Use agents](https://invincible2511.github.io/titrate/how-to/use-agents/).
- A compaction hook for Claude Code, opt-in with `titrate install --compact` or in the guided setup: when a session is compacted, the summary keeps your decisions, open questions, the next step, files changed and test results, plus the folder and git branch. About 200 tokens per compaction and nothing otherwise; it never blocks a compaction. See [Keep what matters when a session is compacted](https://invincible2511.github.io/titrate/how-to/connect-claude-code/#keep-what-matters-when-a-session-is-compacted).
- A guard for Claude Code, opt-in with `titrate install --guard`: shell commands that contain every phrase of a rule in the `[guard]` table of your settings, or of a project's titrate.toml, are stopped and Claude is told why. A safety net for mistakes, not a security boundary. See [Guard risky commands](https://invincible2511.github.io/titrate/how-to/connect-claude-code/#guard-risky-commands).

### Changed

- Held-out accuracy, now on 343 requests including 50 for the 20 new skills: precision 96.7% (was 97.5%), recall 75.4% (was 74.5%), top-3 97.7% (was 98.5%). On the 41 requests for the 17 skills added last: precision 97.2%, recall 85.4%, top-3 100%; on the 302 older ones top-3 is 97.4%, as a few now meet a new skill that shares their words. 114 of 120 skills pass the audit, up from 96 of 100; database-optimizer and python-pro now miss one more of their own example requests to the new database-migrations and error-handling skills.
- One review approves a release on both PyPI and npm: the two publishing jobs wait together, and npm publishes only once PyPI serves the version.
- The npm package page is built from the README's opening line and Features list, so it always matches the PyPI page, and `tools/release.py` sets every version file for a release.

## [0.6.0] - 2026-12-25

### Added

- Memory, off by default: `titrate memory on` keeps notes as Markdown files with a local search index, in folders you control, organised per project. `titrate memory import` copies in the notes of another memory folder without changing the originals. `titrate doctor` shows whether memory is on and how many notes it holds. See [Use memory](https://invincible2511.github.io/titrate/how-to/use-memory/).
- With memory on, `titrate mcp` adds five memory tools (search, get, recent, write, status) for about 650 tokens of standing context; their results mark notes as stored data, not instructions. Several AI tools' servers share one store safely, and backups never block a write. `titrate mcp --http` serves skills and memory over HTTP on 127.0.0.1, so the Windows and WSL sides of one machine can share one server.
- Recall in Claude Code: with memory on, the hook adds up to three pointers (id, title, date) to notes that clearly match a request, each at most once per session, for about 43 tokens a pointer. It reads only, never sends anything anywhere, gives up after 150 ms, and shows only the current project's and global notes. `titrate memory recall off` turns it off.
- Memory that earns its place: Titrate counts how often each note is pointed to, found and opened (ids and dates only, never your prompts), ranks long-unused notes a little lower without ever hiding them, and `titrate memory review` lists notes pointed to but never opened, unused notes and possible duplicates, plus what recall cost and how often its pointers were opened. Nothing is deleted or edited automatically.
- Shared team notes: a project's `titrate.toml` can declare `[memory] notes = "docs/notes"`, and everyone with memory on sees those Markdown notes in that project only. AI tools add to them with `memory_write(team=true)` for you to review and commit. The folder must stay inside the repository; links, oversized files and anything but Markdown are skipped; team note ids hold no local paths, and committed notes never carry another note's id. See [Share a setup with your team](https://invincible2511.github.io/titrate/how-to/share-with-your-team/).
- Memory recall is measured on an independent set of 120 notes and 150 requests written without seeing the code: when a pointer appears it is right 76% of the time, requests no note is about get one 4% of the time, and search finds the right note in its top three 95% of the time. Tests keep it from getting worse. See [How accuracy is measured](https://invincible2511.github.io/titrate/concepts/accuracy/).
- A [memory security model](https://invincible2511.github.io/titrate/concepts/security-model/) page: what is stored where, who can read and write it, and what Titrate does not protect against.
- `npx titrate-ai` on npm, which runs the titrate-ai release of the same version through uv. Releases now publish it from GitHub through npm trusted publishing, with no stored token.
- Homebrew and Scoop: `brew install invincible2511/titrate/titrate`, or `scoop bucket add titrate https://github.com/invincible2511/scoop-titrate` and `scoop install titrate`. Both run the titrate-ai release of the same version through uv, and each repository tests its package on every change.

### Changed

- A project `titrate.toml` is only used when you own it and its folder, and the search for one stops at your home folder and never uses a file at the top of a drive, so a file planted in a shared folder cannot change your projects. Folders whose ownership cannot be confirmed, such as network shares or WSL paths, can be trusted in your own settings with `trusted_projects`. `titrate sync` and `titrate doctor` say which files were skipped and why, and `sync` never writes over a file it skipped.
- On macOS and Linux, Titrate creates its memory files, backups and cache privately (readable only by you), and `titrate memory check` warns when an existing memory folder is readable by others.
- `titrate uninstall --delete-data` keeps your memory notes and says where; `--delete-notes`, or a separate question in the guided setup, deletes them too.
- Releases need nothing after a maintainer approves them: npm publishes from its own protected environment, like PyPI; the release run opens a pull request that points the Claude Code plugin at the new version once PyPI has it, after its tests pass; and the Homebrew tap and Scoop bucket check PyPI daily and update themselves after their install test passes.

## [0.5.0] - 2026-12-24

### Added

- A Claude Code plugin: `/plugin install titrate --marketplace invincible2511/titrate` adds the router hook and the MCP tools, running a released `titrate-ai` through `uvx`, with no skills loaded up front. See [Connect Claude Code](https://invincible2511.github.io/titrate/how-to/connect-claude-code/).
- `titrate doctor` reports the plugin, and warns when `titrate install` also connects Claude Code, which would give every hint and MCP tool twice.
- Codex: `titrate install` adds the MCP server through `codex mcp add`, `titrate uninstall` removes it, and `titrate doctor` finds it, following `CODEX_HOME`.
- An npm launcher, `npx titrate-ai`, which runs the `titrate-ai` release of the same version through uv. It is published from the release workflow once npm trusted publishing is set up.
- [Supported tools and installs](https://invincible2511.github.io/titrate/reference/support/): which AI tools and install methods work, and how.
- A project `titrate.toml` a team commits to its repository: `packs` limits suggestions for everyone working in it, and `rules` names the AI tools whose instruction files should point to Titrate. `titrate sync` applies it, writing a short marked block into AGENTS.md, GEMINI.md and GitHub Copilot's instructions and a rule file for Cursor, and removing them cleanly; `titrate sync --check` tells CI when they are out of date. See [Share a setup with your team](https://invincible2511.github.io/titrate/how-to/share-with-your-team/).
- `titrate doctor` shows the project file it finds and whether its instruction files are in sync.
- An opt-in commit message check for contributors: `git config core.hooksPath .githooks` makes git check each message for a Conventional Commits first line of at most 72 characters and for hidden characters.

### Changed

- Every GitHub Action is pinned by commit, Dependabot proposes updates weekly, and actionlint checks every workflow.
- Suggestions follow the project's packs first, then your own, then every skill, in the Claude Code hook, the MCP tools and `titrate route`. Before, `titrate route` ignored packs.
- CI runs end-to-end scenarios on Linux and Windows for every built wheel, from install to an uninstall that leaves no trace, and runs the npm launcher against the same wheel.
- `tools/ab_terse.py` judges whole listings (all plain, all terse, and terse only where each skill won) on trigger and dev requests, asks each one three times and averages, and uses the held-out set only as a pass or fail gate before writing. A full run with Claude Haiku selected all terse (92.9% against 91.5% for plain) but it failed the held-out gate (97.4% against 99.1%), so every skill keeps its plain description. See [Token costs](https://invincible2511.github.io/titrate/concepts/tokens/).

## [0.4.0] - 2026-12-23

### Added

- `tools/audit_skills.py` checks every skill: what it costs to list, whether the router finds it on requests it never learned from, and which skills it is confused with. CI shows the audit on each run's summary page, and a test fails if fewer skills pass.
- `tools/ab_terse.py` A/B tests the library's terse descriptions with any OpenAI-compatible model or a command such as OpenCode. It decides on trigger and dev requests, measures on the held-out set, and keeps a terse form only with evidence that it is as accurate as the plain one. The first run with a free model answered too few requests to decide, so every skill keeps its plain description for now. `titrate doctor` shows the cost of a terse listing once some forms have passed.
- A "Wrong skill or no skill" issue form and a guide, [Report a wrong skill](https://invincible2511.github.io/titrate/how-to/report-a-wrong-skill/): each report becomes a test request. A bug report form too.

### Changed

- Bundled skills now come with twelve example requests each instead of six, which Burette learns everyday wording from. Four skill descriptions now use everyday wording. On a new held-out set of 293 requests, written from the skill descriptions alone and used only to measure: recall 71.4% to 74.5%, top-3 97.7% to 98.5%, precision 97.9% to 97.5% (one more wrong hint, eight more right ones), and no hints on requests that need no skill. 96 of 100 skills now pass the audit, up from 77 of 102.
- The earlier held-out set is now the dev set (`evals/dev/`): it informed which skills to sharpen, so it no longer counts as held out. On it: precision 85.8% to 90.6%, recall 53.4% to 61.8%, top-3 84.8% to 89.2%. Accuracy tests keep both sets at or above 0.3.0, except that held-out precision may fall to 96% and one held-out request that needs no skill may get a hint.

### Removed

- Two curated skills that overlapped others: `java-architect` (use `spring-boot-engineer`, which covers the same ground) and `sre-engineer` (rarely found; its requests went to `observability-and-instrumentation`, `writing-incident-postmortems` and `cloud-architect`). Titrate now ships 100 skills; packs and settings need no change.

### Fixed

- Automatic hints now work when you choose skill packs. Burette weighed words using only the chosen packs' skills, so even a perfect match scored too low to pass its confidence threshold; it now weighs words across every skill and then suggests only from your packs.
- `titrate install --no-hook --no-mcp --packs ...` saves a pack choice without needing a lasting `titrate` command, so it works through `uvx`, and leaves the recorded hook and MCP settings as they were.
- The docs site is rebuilt only when something it is made from changes.
- PyPI project links: Homepage and Documentation now open the docs site, and Issues and the skill library have their own links. README links work on PyPI too.

## [0.3.0] - 2026-12-23

### Added

- The `titrate-ai` package with a `titrate` command. Skills from ai-skills-library ship inside the package, so it works offline and always matches its version.
- `titrate list` shows every skill, or one role with `--role`, as text or `--json`.
- `titrate route` shows which skills a request would load, using Burette, a local router with no model call. It learns everyday wording from each skill's example requests and speaks only when confident; `--candidates` lists the best few matches.
- `tools/eval_router.py` measures routing accuracy out-of-sample on the library's trigger cases and on held-out requests, and a test guards precision, recall, top-three candidates and false hints against regressions.
- `titrate hook claude-code` runs the router as a Claude Code hook and points to a skill at most once per session.
- `titrate mcp` runs an MCP server with two tools, `find_skill` and `get_skill`, so any MCP client can find and read skills on demand for about 300 tokens of standing context. It reads only text files inside a skill's own folder. It needs the optional extra `titrate-ai[mcp]` once the package is released.
- `titrate doctor` reports the token cost of each way of using Titrate, the AI tools found on the machine and where Titrate is connected, read only. `--budget` warns when the standing cost goes over the user's own limit.
- `titrate install` connects the AI tools found on the machine: a router hook for Claude Code and a `titrate` MCP server entry for Claude Code, Claude Desktop, Cursor, VS Code, OpenCode, Windsurf and Gemini CLI. It only touches installed tools, backs up every file first, never rewrites a file with comments or an entry it did not write, and records each change as it is made. `--packs` limits routing to chosen roles; `--dry-run` shows the plan.
- `titrate uninstall` removes exactly what install added, keeping later edits, and asks whether to keep your data (the default) or delete everything. Anything it cannot remove stays recorded so a later run can finish.
- Guided setup: `titrate setup`, or `titrate` (and `uvx titrate-ai`) with no command in a terminal, asks which skills to offer and how to connect, shows token costs and the full plan, and changes nothing until you confirm. `--packs all` clears an earlier choice of packs.
- A documentation site at https://invincible2511.github.io/titrate/ with a getting-started guide, how-to guides for each AI tool, a command reference generated from the code, concepts (how the router works, how accuracy is measured, token costs, privacy), and the project's privacy policy, terms and professional disclaimer. `SECURITY.md` explains how to report a vulnerability.
- Skills load on Windows even when the install folder plus a long skill name passes the 260 character path limit.
- One-line installers, `install.sh` (macOS, Linux, WSL) and `install.ps1` (Windows), install uv if needed and Titrate, then start the guided setup.
- A release workflow publishes to PyPI through trusted publishing, with build provenance and changelog notes on a GitHub release.
- CI puts router accuracy and token costs on each run's summary page and audits dependencies with pip-audit.
- macOS tests run in their own workflow, weekly, on release tags and on demand, so a slow macOS runner never holds up CI. Every job has a time limit.
- A code of conduct (Contributor Covenant 2.1).

### Fixed

- CI's Windows package test now installs the wheel; it never ran before because of how the interpreter path was given to uv.
- `titrate doctor` now recognises the Claude Code hook in the form `titrate install` writes, finds OpenCode and VS Code (GitHub Copilot) connections, and follows `CLAUDE_CONFIG_DIR`. It reports the MCP tools as not available, instead of failing, when the MCP extra cannot load.
- `titrate install` skips MCP entries when the MCP extra is not installed, and the entry it asks you to paste shows the full nesting for each tool.
