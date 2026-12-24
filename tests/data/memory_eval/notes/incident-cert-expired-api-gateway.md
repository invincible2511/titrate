---
title: Expired TLS certificate on the API gateway
description: Outage when the gateway certificate expired and clients failed the TLS handshake
type: root-cause
tags: [incident, tls, certificates]
---
All API clients failed with certificate expired errors for 50 minutes on a Sunday.
The gateway cert had been bought by hand two years earlier and the renewal reminder went to a mailbox nobody reads.
Fix on the day: issued a new cert and uploaded it to the gateway.
Follow up: moved the gateway to automatic renewal (see the cert automation note) and added an expiry check that alerts 21 days ahead.
