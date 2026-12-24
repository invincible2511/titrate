---
title: Staging config shipped to production
description: Incident where production started using staging settings after a release
type: root-cause
tags: [incident, config, deploy]
---
After a release, production pointed at the staging database and the payment sandbox for 12 minutes.
The release used the default values file, which had staging settings in it, because the prod values file name was mistyped in the workflow.
Fixes: default values hold no environment specific settings, the app refuses to start if its environment name does not match the database's tag, and the workflow fails if the values file is missing.
