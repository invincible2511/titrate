---
title: When to write an architecture decision record
description: Our rule for recording decisions that are hard to reverse
type: decision
tags: [team, adr, documentation]
---
Write an ADR for anything that is expensive to undo: a new datastore, a new language, a public API change, a vendor choice.
One page: context, decision, options considered, consequences.
Open it as a PR in the docs repo. It is accepted when two people from different teams approve.
ADRs are never edited after acceptance; write a new one that supersedes it.
