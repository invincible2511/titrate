---
title: Automatic TLS certificate renewal
description: How certificates are issued and renewed without manual steps
type: decision
tags: [security, tls, certificates]
---
All public certificates come from an ACME issuer through the cluster's certificate manager and renew 30 days before expiry.
The API gateway and the CDN use the cloud provider's managed certificates, which renew themselves.
A daily check probes every public hostname and alerts if any certificate expires within 21 days.
No more certificates bought by hand.
