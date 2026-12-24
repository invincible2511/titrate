---
title: Checkout end to end test clicks too early
description: Why the browser test for checkout failed about one run in ten
type: root-cause
tags: [flaky-test, e2e, checkout]
---
The pay button is inside a drawer that slides in. The test clicked as soon as the button existed, while it was still moving, and the click landed on the overlay.
Fix: wait for the button to be visible and stable (the runner's actionability checks) instead of a fixed sleep, and turn off animations in the test environment.
Do not add retries to hide this kind of thing.
