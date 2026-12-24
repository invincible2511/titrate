---
title: Passwords are hashed with argon2id
description: Decision on the password hashing algorithm and parameters
type: decision
tags: [security, passwords, authentication]
---
Use argon2id with 64 MB memory, 3 iterations and parallelism 1. Tune so one hash takes about 250 ms on production hardware.
Existing bcrypt hashes are upgraded on the next successful login.
Never write our own scheme, and never use plain SHA or MD5 for passwords.
