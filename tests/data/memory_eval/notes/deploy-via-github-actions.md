---
title: Releases run from the CI release workflow with an approval gate
description: Current way to trigger production releases, replacing the Jenkins job
type: decision
tags: [deploy, ci, github-actions]
supersedes: ["deploy-via-jenkins-pipeline"]
---
As of March, releases no longer go through Jenkins. The Jenkins release job is read only and will be deleted.
Each repo has a release workflow triggered by pushing a version tag.
The production job waits for approval in the production environment; people on the service's rota can approve.
Cluster credentials come from OIDC, so there are no long lived keys.
Reason for the change: Jenkins was a bottleneck on the platform team and nobody owned its plugins.
