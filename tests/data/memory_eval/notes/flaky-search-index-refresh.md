---
title: Search tests read before the index refreshes
description: Why search tests sometimes got no results right after adding documents
type: root-cause
tags: [flaky-test, search, opensearch]
---
Documents become searchable only after the index refreshes, about once a second by default.
Tests indexed a document and searched straight away, so sometimes they got zero hits.
Fix: in tests, index with refresh=wait_for. Do not use that in production code paths; it slows writes.
