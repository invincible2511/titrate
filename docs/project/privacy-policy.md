---
description: "Titrate's privacy policy: it collects nothing. What is stored on your own computer, and how to remove it."
---

# Privacy policy

Last updated: 27 December 2026.

## What Titrate collects

Nothing. Titrate has no accounts, no telemetry, no analytics, no crash reporting and no server. It does not send any information about you, your machine, your requests or your files anywhere. The only other program it runs is your own Claude Code command (`claude mcp`), locally, when you install or uninstall.

## What stays on your machine

Titrate stores your settings, a cache (including small per-session files that record which skills were already suggested and, when memory recall is on, which notes were pointed to, by note id, which ends with the note's file name and so often shows its title; never your requests; deleted after seven days) and a record of the changes it made to your AI tools, all in folders on your own computer. If you turn on memory, which is off by default, it also stores the notes you or your AI tools write and a search index of them, in the same place unless you choose another folder. [Settings and files](../reference/configuration.md) lists them. You can delete them at any time with `titrate uninstall` and **Delete my settings and data** (memory notes need `--delete-notes` or a yes to their own question); there is no copy elsewhere.

## Your AI tools and providers

Titrate works inside AI tools made by others. When your AI tool reads a skill, that text becomes part of what the tool sends to its AI provider. That data is handled under your tool's and provider's own privacy policies, not this one.

## This website

This documentation is hosted on GitHub Pages. GitHub may log visits as described in [GitHub's privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). This site adds no analytics, cookies or tracking of its own. To show the number of stars, your browser asks GitHub's public API for it, at most once an hour, and keeps the number, your choice of light or dark and which parts of the page list are open in its own storage.

## Changes

Any change to this policy will be listed in the [changelog](changelog.md) and shown here with a new date.
