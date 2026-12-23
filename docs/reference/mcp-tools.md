# MCP tools

`titrate mcp` runs a stdio MCP server with two tools. Their definitions cost about 300 tokens of context per session.

## find_skill

Find skills that fit a task.

| Argument | Type | Default | Meaning |
|---|---|---|---|
| `request` | string | required | The task, in the user's words |
| `limit` | integer | 3 | How many skills to return, from 1 to 10 |

Returns a list, best first:

```json
[
  {
    "name": "drafting-difficult-emails",
    "summary": "Drafts a hard email, such as saying no, chasing a late reply, apologising, raising a problem or delivering bad news, in two tone variants with subject lines.",
    "score": 15.81
  }
]
```

The score is Burette's relevance score. It has no fixed scale; compare results with each other, not with a threshold.

## get_skill

Read a skill's instructions.

| Argument | Type | Default | Meaning |
|---|---|---|---|
| `name` | string | required | A skill name from `find_skill` |
| `file` | string | `""` | A supporting file of that skill; leave empty for its `SKILL.md` |

Returns the file's text. Only text files (`.md`, `.txt`, `.yml`, `.yaml`) inside that skill's own folder can be read, up to 256 KB. An unknown skill returns an error suggesting `find_skill`; an unknown file returns an error listing that skill's supporting files.
