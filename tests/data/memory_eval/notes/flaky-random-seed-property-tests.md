---
title: Reproducing rare property test failures
description: How to replay a property based test failure that happened once in CI
type: reference
tags: [flaky-test, property-testing, hypothesis]
---
The property tests use random inputs, so a failure can show up once and then not again.
The failure output prints the seed and the shrunk example. Copy both into the ticket.
Re-run locally with the printed seed, or add the example with @example so it runs every time.
CI keeps the example database as an artifact; download it to replay all failures.
These are real bugs, not flakiness; do not quarantine them.
