---
title: Where helm values live for each environment
description: Map of the values files for staging and production and what goes in each
type: reference
tags: [helm, kubernetes, config]
---
Each service has deploy/chart/ with values.yaml as shared defaults.
values-staging.yaml and values-prod.yaml override per environment.
Replica counts, resource limits and autoscaling bounds go in the environment files, never in the default file.
Secrets are not in values; they come from the secrets operator by name.
Change the prod file in its own PR so the reviewer sees exactly what changes in production.
