---
title: Invoice files moved out of a public bucket
description: Security fix for invoice PDFs that anyone with the link could read
type: root-cause
tags: [security, storage, invoices]
---
Invoice PDFs were in a bucket with public read so that links in emails worked. Names were guessable (the invoice number), so anyone could read other customers' invoices.
Fix: the bucket is private with public access blocked at account level, and the app hands out signed URLs that expire in 15 minutes.
Emails link to the app, which checks the login and then redirects to a signed URL.
