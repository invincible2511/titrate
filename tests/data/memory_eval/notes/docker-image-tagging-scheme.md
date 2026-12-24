---
title: Container images are tagged with the git sha
description: Decision on how we tag the images we build and push
type: decision
tags: [docker, ci, images]
---
Every image is tagged with the full git commit sha. Release builds also get the version tag.
Never deploy latest; the cluster rejects it by policy.
Reason: during one incident we could not tell which code was running because two deploys both said latest.
Images older than 90 days without a version tag are cleaned out of the registry.
