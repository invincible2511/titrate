# Security policy

## Reporting a vulnerability

Please report security problems privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. Do not open a public issue for a security problem.

Include what you found, how to reproduce it, and the version (`titrate --version`). You will get a first reply within seven days, and fixes ship in a patch release with a security advisory.

## Supported versions

Before version 1.0, only the latest release receives fixes.

## Scope

Titrate runs on your machine. The areas that matter most are:

- the MCP server's `get_skill` tool, which must never read files outside a skill's own folder;
- `titrate install` and `uninstall`, which edit other tools' settings files;
- the router hook, which runs on every request in Claude Code.
