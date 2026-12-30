---
description: "How Titrate's router, Burette, matches your request to the right AI skill on your own machine, with no model call and nothing sent anywhere."
---

# How Burette picks a skill

Burette is Titrate's router. Like the lab tool it is named after, its job is to dispense exactly the drop needed. It runs on your machine, makes no model call, and sends nothing anywhere.

## What it knows about each skill

For every skill Burette builds a small word index from three sources:

- the skill's **name**, weighted three times, because it is the strongest signal;
- its **description**;
- its **example requests**: a handful of things a real person might type when they need the skill, written in everyday words. These come from the trigger cases in [ai-skills-library](https://github.com/invincible2511/ai-skills-library). They teach Burette that "a hard email to my landlord" and "chasing a client who has not paid" belong to the difficult-emails skill, even though neither uses the skill's own words.

Words are reduced to a common stem ("queries" and "query" match), American and British spelling count as the same word ("organize" and "organise") and filler words ("please", "my", "can") are ignored. Pasted material only counts when you typed almost nothing around it, so a pasted log does not drown out what you asked.

## How it scores a request

Each skill gets a BM25 score, the same ranking idea search engines have used for decades: rare words that appear in the request and in the skill count for a lot, common ones for little.

## When it speaks

A wrong hint costs tokens and trust, so Burette only speaks automatically when it is confident:

- the best skill must score highly and match several words of the request;
- in a message of up to twelve words, some of them must be in the skill's own name or description, not only in its example requests;
- it must clearly beat the runner-up. If two skills are nearly tied and both qualify, both are suggested; if the runner-up is close but weak, Burette stays quiet.

## When it is unsure

A short request, such as "make this SQL query faster", has too few words for that. When no skill stands out, but the best one scores well and matches most of what you asked, Burette adds one line with the names of up to three possible skills. The AI knows your whole conversation, so it decides whether one of them fits. Words in a skill's own name and description count for more than words from its example requests. Each name is shown this way at most once per session, and a later request can still bring a clear hint for it.

When your message has several lines, Burette asks about each short line on its own before it looks at longer lines and the whole message. So a greeting, code, a log or an email around your request does not hide it. Long text matches some skill by chance, so it only counts when a skill covers half of it. Of a very long message, Burette reads the start and the end.

Notes on the same line, as in "shorten this: met the caterer, budget is 12k", are told apart by length. Greetings, thanks and short lead-ins such as "Task:" or "Urgent -" are set aside. When what is left opens with a short sentence, that sentence is the request. The rest only counts when a skill covers much of the whole line, when you name the skill, or when a later sentence is a question. This is a guess, and [about one in five](accuracy.md#results) such messages still gets a line it does not need. Put the notes on a new line to avoid it. An unusual lead-in before a long story, as in "Client project - we moved last month and ...", can still hide the request.

When nothing comes close, nothing is added to the conversation. An AI tool connected through [MCP](../reference/mcp-tools.md) can still ask Burette for its best few candidates with `find_skill`; there are no thresholds on that path, and the AI judges which candidate fits.

The thresholds were not guessed: they were chosen by measuring many settings and keeping the one with the best balance, as described in [How accuracy is measured](accuracy.md).

## Speed

The index is built once and cached. It is rebuilt only when a skill or its examples change, or when you choose different packs. Setup builds it, so your first message does not wait. Matching takes about a millisecond; nearly all of the wait is Python starting. In 0.10.0 the whole hook takes about half as long as in 0.9.0. On a very busy Windows laptop the middle time was 1.6 seconds per message (3.4 in 0.9.0) and the best 0.4 (1.1). On Linux in WSL it was 0.5 seconds (1.1), at best 0.14 (0.35). With memory on, Burette also looks through your notes, so it gains less: 1.8 seconds on Windows (3.0).
