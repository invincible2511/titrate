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


class Changed(NewError):
    """The file is not as it was when the user opened it."""


def _path(kind: str, name: str) -> Path:
    if kind not in ("skill", "agent"):
        raise NewError("choose skill or agent")
    if not NAME.fullmatch(name) or len(name) > NAME_MAX:
        raise NewError(f"{name!r} is not a usable name: use lowercase words joined by hyphens, starting with a letter")
    return mine_dir() / "skills" / name / "SKILL.md" if kind == "skill" else mine_dir() / "agents" / f"{name}.md"


def _load(path: Path) -> tuple[str, dict]:
    """(text, what is in it), or ("", {}) when there is no such file."""
    import yaml

    try:
        text = path.read_text(encoding="utf-8")
        return text, yaml.safe_load(text) if path.suffix == ".yml" else {}
    except FileNotFoundError:
        return "", {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise NewError(f"{path.name} cannot be read ({exc}); open it in an editor") from exc


def read(kind: str, name: str) -> dict:
    """One of the user's own skills or agents, taken apart for editing."""
    import hashlib

    from .router import plain_path
    from .skills import split_front_matter

    path = _path(kind, name)
    text, _ = _load(path)
    if not text:
        raise NewError(f"you have no {kind} called {name}")
    try:
        meta, body = split_front_matter(text)
    except ValueError as exc:
        raise NewError(f"{path.name} cannot be read ({exc}); open it in an editor") from exc
    more, cases = _load(path.with_name("triggers.yml")) if kind == "skill" else ("", {})
    if not isinstance(cases or {}, dict):
        raise NewError("triggers.yml has no should_trigger list; open it in an editor")
    examples = _texts((cases or {}).get("should_trigger"), "should_trigger in triggers.yml")
    tools = _texts(meta.get("tools"), f"tools in {path.name}")
    return {"kind": kind, "name": name, "description": str(meta.get("description") or ""), "body": body.strip("\n"),
            "examples": examples, "tools": tools,
            "file": plain_path(path), "seen": hashlib.sha256(f"{text}\0{more}".encode()).hexdigest()}


def _texts(value, where: str) -> list[str]:
    """A list of text, or a refusal: what an editor leaves out would be gone after it saves."""
    if not isinstance(value or [], list) or any(not isinstance(v, str) for v in value or []):
        raise NewError(f"{where} must be a list of text; put quotes around an entry with a colon in it, in an editor")
    return list(value or [])


def _plain(value):
    return " ".join(value.split()) if isinstance(value, str) else [_plain(v) for v in value] if isinstance(value, list) else value


def _with(text: str, key: str, value: str | list[str]) -> str:
    """YAML with one top-level key set. Everything else stays as it was written, and so do the entries a list keeps."""
    import yaml

    before = yaml.safe_load(text) or {}
    old = before.get(key)
    if _plain(old or type(value)()) == _plain(value):
        return text
    new = f"{key}: {json.dumps(value, ensure_ascii=False)}"   # JSON is valid YAML
    # the key's line, and those below that belong to it: indented, or an entry of its list, with any comments between
    found = re.search(rf"(?m)^{key}:.*(?:\n(?:[ \t]*(?:#.*)?\n)*(?:[ \t]+[^\s#]|-(?=\s)|[\]}}]).*)*", text)
    first, *lines = found[0].split("\n") if found else [""]
    starts = [i for i, line in enumerate(lines) if re.match(r"\s*-\s", line)]
    if value and isinstance(old, list) and len(starts) == len(old) and re.fullmatch(rf"{key}:\s*(#.*)?", first):
        dash = re.match(r"\s*", lines[starts[0]])[0] if starts else "  "
        kept = {_plain(entry): lines[a:b] for entry, a, b in zip(old, starts, [*starts[1:], len(lines)], strict=True)}
        new = "\n".join([first, *lines[:starts[0]], *(line for v in value for line in kept.get(
            _plain(v), [f"{dash}- {json.dumps(v, ensure_ascii=False)}"]))]) if starts else new
    new = text[:found.start()] + new + text[found.end():] if found else f"{text.rstrip()}\n{new}\n".lstrip("\n")
    try:
        same = _plain((yaml.safe_load(new) or {}).pop(key, None)) == _plain(value) and (
            {k: v for k, v in yaml.safe_load(new).items() if k != key} == {k: v for k, v in before.items() if k != key})
    except yaml.YAMLError:
        same = False
    if not same:
        raise NewError(f"{key} cannot be changed here without touching the rest of its file; change it in an editor")
    return new


def save(kind: str, name: str, description: str, body: str, examples: list[str] | tuple = (), tools: list[str] | tuple = (),
         seen: str | None = None) -> None:
    """Write a new skill or agent, or change the one that read() returned `seen` for. What the editor does not show, such
    as other front matter and supporting files, stays."""
    from .agents import TOOLS
    from .router import write_atomic
    from .skills import FRONT_MATTER

    path, description = _path(kind, name), " ".join(description.split())
    if not description or not description.isprintable():
        raise NewError("describe what it does and when to use it, in the words people would type")
    if not body.strip():
        raise NewError("write the instructions first")
    examples = [e for e in (" ".join(e.split()) for e in examples) if e]
    if any(t not in TOOLS for t in tools):
        raise NewError(f"choose its tools from: {', '.join(TOOLS)}")
    if seen is None:
        create(kind, name, description)
    elif read(kind, name)["seen"] != seen:
        raise Changed(f"{name} was changed in another program since you opened it, so nothing was saved")
    head = FRONT_MATTER.match(_load(path)[0].lstrip(chr(0xFEFF)))[1]
    head = _with(head, "description", description)
    if kind == "agent":
        head = _with(head, "tools", list(tools))
    files = {path: f"---\n{head.strip()}\n---\n\n{body.strip()}\n"}
    if kind == "skill":
        cases = path.with_name("triggers.yml")
        old = _load(cases)[0]
        new = _with(old, "should_trigger", examples)
        if new != old:
            files[cases] = new if new.endswith("\n") else new + "\n"
    try:
        for file, text in files.items():   # only once all of them are known to be right
            write_atomic(file, text, newline="\n")
    except OSError as exc:
        raise NewError(f"could not write {file.name} ({exc.strerror or exc})") from exc
