---
description: "Pick the skill packs that match your work, such as developer, teacher, small business owner or mechanic, so Titrate suggests more focused skills."
---

# Choose skill packs

Skills are grouped into packs by role: teacher, software developer, small business owner, mechanic and more, plus a curated pack of developer skills from other open collections. By default Burette considers every skill. Choosing only the packs you need makes its suggestions more focused.

## See the packs

```bash
titrate list
```

The skills are grouped under their pack names. To see one pack:

```bash
titrate list --role teacher
```

## Choose packs

```bash
titrate install --packs teacher,student
```

Use the names shown by `titrate list`, separated by commas. Your choice is saved in your [settings file](../reference/configuration.md) and used by the router hook, the MCP tools and `titrate route`. Run the command again with a different list to change it.

To go back to every skill, remove the `packs` line from the settings file.

A project can choose packs for everyone who works on it; see [Share a setup with your team](share-with-your-team.md).
