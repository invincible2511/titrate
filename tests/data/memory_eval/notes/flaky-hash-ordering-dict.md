---
title: Assertions that depend on set ordering
description: Why tests comparing a set turned into a list failed now and then
type: root-cause
tags: [flaky-test, python, ordering]
---
Tests did assert list(tags) == ["a", "b"] where tags was a set. Set order for strings changes between runs because of hash randomisation.
Fix: compare sets, or sort before comparing.
Dicts keep insertion order, sets do not. PYTHONHASHSEED=0 hides it but is not a fix.
