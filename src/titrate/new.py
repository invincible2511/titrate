"""Start your own skill or agent from a template, in a folder that updates never touch and uninstall never deletes."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .skills import mine_dir

NAME = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
NAME_MAX = 64

SKILL = """---
name: "{name}"
description: {description}
---

# {title}

One or two sentences on what this skill produces and why.

## When to use

## When not to use

## Inputs to ask for

## Steps

1.

## Output format

## Example

## Limits and safety
"""

TRIGGERS = """# Requests that should pick this skill, in the words people type. Burette, Titrate's router, learns from them.
should_trigger:
  - "a short request someone might type"
  - "a longer request, with the details a real person would give"
"""

AGENT = """---
name: "{name}"
description: {description}
tools: [read, search]
---

One paragraph: the role, and why it works in its own context.

## How

1.

## Return

## Limits
"""


class NewError(Exception):
    pass


def create(kind: str, name: str, description: str) -> list[Path]:
    """Write the template for a new skill or agent; returns the files written. Raises NewError when it cannot."""
    from . import agents, skills

    if not NAME.fullmatch(name) or len(name) > NAME_MAX:
        raise NewError(f"{name!r} is not a usable name: use lowercase words joined by hyphens, starting with a letter, "
                       f"up to {NAME_MAX} characters, such as writing-release-notes")
    description = " ".join(description.split())
    if not description:
        raise NewError("describe what it does and when to use it, in the words people would type")
    if not description.isprintable():
        raise NewError("the description holds characters that cannot be shown; type it again")
    taken = {s.name for s in skills.discover()} if kind == "skill" else {a.name for a in agents.discover()}
    if name in taken:
        raise NewError(f"there is already a {kind} called {name}; pick another name")
    quoted = json.dumps(description, ensure_ascii=False)   # valid YAML, whatever the description holds
    if kind == "skill":
        folder = mine_dir() / "skills" / name
        files = {folder / "SKILL.md": SKILL.format(name=name, description=quoted,
                                                   title=name.replace("-", " ").capitalize()),
                 folder / "triggers.yml": TRIGGERS}
    else:
        files = {mine_dir() / "agents" / f"{name}.md": AGENT.format(name=name, description=quoted)}
    if any(p.exists() for p in files):
        raise NewError(f"{next(p for p in files if p.exists())} already exists")
    written = []
    try:
        for path, text in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            written.append(path)
    except OSError as exc:
        for done in written:
            done.unlink(missing_ok=True)
        raise NewError(f"could not write {path} ({exc.strerror or exc})") from None
    return list(files)
