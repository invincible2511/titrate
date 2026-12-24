---
title: Missing await in a notification test leaking into other tests
description: Why a failure showed up in an unrelated test file
type: root-cause
tags: [flaky-test, async, javascript]
---
A test in the notifications file called sendDigest() without await. The promise rejected after the test had finished, and the runner reported the error in whichever test was running next.
Fix: await it, and turn on the lint rule for floating promises in test files.
Hint: if the stack trace points to code the failing test does not use, look for unawaited promises.
