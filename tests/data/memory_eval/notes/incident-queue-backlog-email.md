---
title: Transactional email delayed by provider throttling
description: Incident where password reset and receipt emails arrived hours late
type: root-cause
tags: [incident, email, queues]
---
Password reset emails took up to 3 hours to arrive.
The email provider started throttling us after a marketing send used the same account and sender.
The queue backed up because workers kept retrying at full speed.
Fixes: a separate provider sub account and sender for marketing, a priority queue for password resets, and workers that back off on throttling responses.
Alert when the email queue age goes over 5 minutes.
