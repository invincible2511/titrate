# Token costs

Every word in an AI tool's context costs tokens: money on paid plans, speed and attention on all of them. Skills add to that context, and how they are added makes a large difference.

## Three ways to give an AI tool skills

| Way | What the AI sees every session | Cost with 100 skills |
|---|---|---|
| **List every skill up front** (how most collections work) | each skill's name and description | about 11,500 tokens |
| **Titrate's router hook** | nothing, until a request clearly needs a skill; then one short line | 0, plus about 40 per hint |
| **Titrate's MCP tools** | two small tool definitions; skills only when the AI asks | about 300 |

Listing grows with every skill added. The router and MCP tools stay flat: Titrate can offer hundreds of skills for the same standing cost as a handful.

When a skill is actually used, its full instructions are read: a median of about 1,900 tokens, measured with the library's `tools/measure.py`. That cost is the same however the skill was found; the difference is that Titrate never pays it for skills you do not use.

## See your own numbers

```bash
titrate doctor
```

It measures these costs from the skills you have, using an estimate of four characters per token. See [Check your token costs](../how-to/check-costs.md).

## Why not compress skills into codes?

It is tempting to squeeze descriptions into symbols or shorthand. We measured one skill description written five ways with OpenAI's open o200k tokenizer (other models' tokenizers differ in detail, not in direction):

| Format | Tokens |
|---|---|
| Plain English | 92 |
| Terse English | 45 |
| Symbols and maths notation | 55 |
| Base64 "binary" | 400 |

Tokenizers are built for ordinary language, so codes often cost more, and they lose the everyday words people type, which matching depends on. Terse English is the efficient form, and a router that keeps skills out of the context until needed beats any compression.
