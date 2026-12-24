---
title: Public API stays REST rather than GraphQL
description: Why we decided not to offer GraphQL for the public API
type: decision
tags: [api, graphql, rest]
---
We looked at GraphQL for the public API in the spring.
We stayed with REST because customers mostly use simple scripts and curl, HTTP caching and per endpoint rate limits are simpler, and our resources are not deeply nested.
The web app may use a GraphQL layer internally later; that is a separate decision.
