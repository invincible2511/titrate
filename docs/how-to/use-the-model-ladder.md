---
title: "Send simple chores to a cheaper or local model"
description: "Hand log reading, summaries and other simple file chores to a cheaper or local model such as Ollama, so your main AI model reads fewer tokens."
---

# Use the model ladder

Plenty of work in a session is simple: find the failing test in a long log, list the TODOs in a few files, summarise a document, check whether two files agree. Your main model can do it, but it has to read every line first, and those tokens are the expensive ones. The model ladder hands such chores to a cheaper model, local or hosted, which reads the files and sends back a short answer.

It is off until you set it up, and nothing is sent anywhere before then.

## Set it up

Add a `[ladder]` table to your [settings](../reference/configuration.md), for any service that speaks the OpenAI chat completions API.

A model on your own machine, for example with [Ollama](https://ollama.com):

```toml
[ladder]
base_url = "http://localhost:11434/v1"
model = "qwen2.5-coder:7b"
```

A hosted model, for example a free one on OpenRouter:

```toml
[ladder]
base_url = "https://openrouter.ai/api/v1"
model = "the-model-id"
api_key_env = "OPENROUTER_API_KEY"
```

`api_key_env` is the name of an environment variable that holds the key; the key itself never goes in the settings file. Plain `http` is accepted only for a model on this machine, and never sent through a proxy, so your text never crosses a network unencrypted; Titrate never follows a redirect to somewhere else. `titrate doctor` shows the model in use, or what is wrong with the table.

## Use it

From a terminal:

```bash
titrate chore "Which tests failed, and why?" --file build.log
titrate chore "List every TODO with its file" --file src/app.py --file src/db.py
```

From your AI tool: with the ladder set up, `titrate mcp` adds a `chore` tool, so the AI can hand a task and the paths of the files to your cheaper model instead of reading them itself. It sends only text files inside the folder the AI tool works in, and refuses hidden or secret-looking ones such as `.env` or `id_rsa`, so a prompt injection cannot easily send your keys. It costs about 120 tokens of standing context, only while the ladder is set up, and the shared `titrate mcp --http` server never offers it.

The answer comes from a smaller model, so it is marked as such and worth checking before you rely on it. Chores suit tasks with a short, checkable answer; leave judgement calls and code changes to your main model.

## What it saves

Titrate keeps a running count of chores, the tokens the cheaper model used, and the size of the files it read so your main model did not have to. `titrate doctor` shows it, for example: `Model ladder: qwen2.5-coder:7b at localhost; 12 chores since 2026-12-25, about 48000 tokens of files it read so your main model did not`. Your main model still pays for the task it writes and the answer it reads, which are usually a small fraction of the files.

To see how well your model does before relying on it, run `python tools/eval_ladder.py` from a checkout of Titrate: it hands your model ten chores with checkable answers, such as finding the failing test in a log or counting server errors, and reports how many it got right and how many tokens of file text it read in place of your main model.

Measured in December 2026 with `nvidia/nemotron-3.5-lightning:free` on OpenRouter: 10 of 10 chores right. The ten chores are deliberately small, so they show whether a model can be trusted with a chore, not how much it saves; the saving grows with the size of the files you hand over. Free models are often rate limited: if every chore fails with `429 Too Many Requests`, try another model or a local one.

## What is sent

Only the task and the files named for that chore go to the model, along with a short instruction that the text is material to work on, never instructions. Files must be text, up to 200,000 characters in all. A hosted service handles what you send under its own terms; use a local model for anything you would not paste into that service yourself.
