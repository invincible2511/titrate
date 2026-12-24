---
title: Releases run through the Jenkins release job
description: Old decision on where production releases are triggered
type: decision
tags: [deploy, ci, jenkins]
---
All services release from the release-prod Jenkins job.
Parameters are the service name and the git tag.
Only the platform team has permission to run it; ask in the platform channel.
We chose Jenkins because it already had credentials for the clusters.
