"""A/B test terse skill descriptions against plain ones, with a real model choosing skills from a listing.

    python tools/ab_terse.py --backend openai --model llama3.1        # a local Ollama model
    python tools/ab_terse.py --backend command --command "opencode run -m opencode/nemotron-3.5-lightning-free"

The model sees the full skill listing and a batch of numbered requests, and answers with the one skill it would load
for each, or `none`. It runs in two phases, so the requests that decide are never the ones that measure:

  decide   trigger requests (the first few should_trigger requests and near misses of every skill) and the dev set
           (evals/dev), each answered once from the plain listing and once from an all-terse listing. Per skill,
           terse wins (decision D9) only when it costs fewer tokens, the model picks the skill at least as often for
           requests that need it, and no more often for requests that do not. A skill with fewer than two
           requests answered under both listings has no evidence, so it stays plain.
  measure  the held-out set (evals/heldout), never used for any decision, answered once from the plain listing and
           once from the listing actually chosen: terse where it won, plain elsewhere.

`--write` records each skill's winner in the terse file (`use: terse` or `use: plain`), and refuses when fewer than
90% of the deciding requests were answered under both listings. Answers are cached per
backend and model, so an interrupted run resumes and a different model starts fresh.

Backends:
  openai   any OpenAI-compatible chat API: --base-url (default http://localhost:11434/v1, Ollama) and --model;
           the key, if needed, comes from the OPENAI_API_KEY environment variable
  command  any command line; it gets one more argument, an instruction to read a prompt file in the cache folder
           (the command runs there), and must print the reply
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.request
from pathlib import Path

import yaml
from eval_router import load_heldout

from titrate.doctor import tokens
from titrate.router import discover
from titrate.skills import content_root

BATCH = 25
PER_SKILL_SHOULD = 4
PER_SKILL_SHOULD_NOT = 2
MIN_EVIDENCE = 2      # compared requests a skill needs before its terse form can win
MIN_ANSWERED = 0.9    # share of requests answered under every listing before --write may record winners

PROMPT = """You choose which skill an AI assistant should load for a user's request.

Skills (name: description):
{listing}

For each numbered request below, answer with the name of the ONE skill that fits it best, or "none" if no skill is
clearly needed. Reply with only a JSON object mapping each number to a skill name or "none", for example
{{"1": "some-skill", "2": "none"}}.

Requests:
{requests}
"""


def description_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def load_terse(path: Path) -> dict[str, dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    return {e["skill"]: e for e in data if isinstance(e, dict) and isinstance(e.get("skill"), str)
            and isinstance(e.get("terse"), str) and e["terse"].strip()}


def decision_requests(root: Path, known: set[str]) -> list[dict]:
    """Trigger requests and the dev set, each with the skill it needs (`expect`) or must not get (`avoid`)."""
    items = []
    for path in sorted((root / "evals" / "triggers").glob("*.yml")):
        case = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(case, dict) or case.get("skill") not in known:
            continue
        items += [{"prompt": p, "expect": case["skill"]} for p in (case.get("should_trigger") or [])[:PER_SKILL_SHOULD]]
        items += [{"prompt": p, "avoid": case["skill"]} for p in (case.get("should_not_trigger") or [])[:PER_SKILL_SHOULD_NOT]]
    dev = root / "evals" / "dev"
    items += [e for e in (load_heldout(dev) if dev.is_dir() else []) if e["expect"] in known | {"none"}]
    return items


def measure_requests(root: Path, known: set[str]) -> list[dict]:
    heldout = root / "evals" / "heldout"
    return [e for e in (load_heldout(heldout) if heldout.is_dir() else []) if e["expect"] in known | {"none"}]


def listing(skills, terse: dict[str, dict] | None) -> str:
    lines = []
    for s in skills:
        text = terse[s.name]["terse"] if terse and s.name in terse else s.description
        lines.append(f"- {s.name}: {text}")
    return "\n".join(lines)


def ask_openai(prompt: str, base_url: str, model: str) -> str:
    body = json.dumps({"model": model, "temperature": 0, "messages": [{"role": "user", "content": prompt}]})
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=body.encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    if os.environ.get("OPENAI_API_KEY"):
        req.add_header("Authorization", "Bearer " + os.environ["OPENAI_API_KEY"])
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.load(resp)["choices"][0]["message"]["content"] or ""


def ask_command(prompt: str, command: str, workdir: Path) -> str:
    file = workdir / f"prompt-{description_hash(prompt)}.md"
    file.write_text(prompt + "\nReply with only the JSON object.\n", encoding="utf-8")
    instruction = f"Read the file {file.name} in this folder and do what it says. Reply with only the JSON object."
    try:
        done = subprocess.run([*shlex.split(command), instruction], cwd=workdir, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        return ""   # a hung call counts as no answer; the batch is retried once, then marked unanswered
    finally:
        file.unlink(missing_ok=True)
    return done.stdout or ""


def safe_ask(ask, prompt: str) -> str:
    try:
        return ask(prompt) or ""
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:   # network, HTTP or malformed replies
        print(f"  no answer: {exc}", file=sys.stderr)
        return ""


def parse(reply: str, count: int) -> dict[int, str] | None:
    found = re.findall(r"\{[^{}]*\}", reply or "", re.S)
    for chunk in reversed(found):
        try:
            data = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        answers = {int(k): str(v).strip().strip("`").lower() for k, v in data.items() if str(k).isdigit()}
        if len(answers) >= count * 0.8:
            return answers
    return None


def run(items: list[dict], variants: dict[str, str], ask, cache: Path, identity: str) -> dict[str, list[str]]:
    """Answers per variant (name -> listing text), in request order; '?' where the model gave no usable answer."""
    cache.mkdir(parents=True, exist_ok=True)
    out = {}
    for variant, text in variants.items():
        answers = []
        for start in range(0, len(items), BATCH):
            chunk = items[start:start + BATCH]
            numbered = "\n".join(f"{i}. {it['prompt']}" for i, it in enumerate(chunk, 1))
            prompt = PROMPT.format(listing=text, requests=numbered)
            key = cache / f"{variant}-{description_hash(identity + chr(0) + prompt)}.json"
            if key.exists():
                got = {int(k): v for k, v in json.loads(key.read_text(encoding="utf-8")).items()}
            else:
                got = None
                for _ in range(2):
                    got = parse(safe_ask(ask, prompt), len(chunk))
                    if got:
                        break
                if got:
                    key.write_text(json.dumps(got), encoding="utf-8")
            answers += [(got or {}).get(i, "?") for i in range(1, len(chunk) + 1)]
            print(f"  {variant}: {min(start + BATCH, len(items))}/{len(items)}", file=sys.stderr)
        out[variant] = answers
    return out


def score(items: list[dict], answers: dict[str, list[str]], skills, terse) -> dict:
    """Accuracy per variant and, for a plain/terse pair, each skill's winner under D9.

    Only requests every variant answered are compared, so a gap in one variant never counts against it.
    """
    per = {s.name: {"skill": s.name, "needed": 0, "plain_tokens": tokens(f"- {s.name}: {s.description}"),
                    "terse_tokens": tokens(f"- {s.name}: {terse[s.name]['terse']}") if s.name in terse else None,
                    **{f"{v}_{n}": 0 for v in {"plain", "terse", *answers} for n in ("hits", "wrong")}} for s in skills}
    overall = {v: {"right": 0, "total": 0} for v in answers}
    compared = 0
    for i, it in enumerate(items):
        if any(got[i] == "?" for got in answers.values()):
            continue
        compared += 1
        for variant, got in answers.items():
            pick = got[i]
            overall[variant]["total"] += 1
            if "expect" in it:
                right = pick == it["expect"]
                overall[variant]["right"] += right
                if it["expect"] in per:
                    per[it["expect"]]["needed"] += variant == "plain"
                    per[it["expect"]][f"{variant}_hits"] += right
                if not right and pick in per:
                    per[pick][f"{variant}_wrong"] += 1
            else:
                right = pick != it["avoid"]
                overall[variant]["right"] += right
                if not right and it["avoid"] in per:
                    per[it["avoid"]][f"{variant}_wrong"] += 1
    for row in per.values():
        row["use"] = "terse" if (row["needed"] >= MIN_EVIDENCE
                                 and row["terse_tokens"] is not None and row["terse_tokens"] < row["plain_tokens"]
                                 and row["terse_hits"] >= row["plain_hits"]
                                 and row["terse_wrong"] <= row["plain_wrong"]) else "plain"
    chosen = sum(r["terse_tokens"] if r["use"] == "terse" else r["plain_tokens"] for r in per.values())
    return {
        "accuracy": {v: round(o["right"] / o["total"], 3) if o["total"] else 0.0 for v, o in overall.items()},
        "compared": compared,
        "requests": len(items),
        "listing_tokens": {"plain": sum(r["plain_tokens"] for r in per.values()),
                           "all_terse": sum(r["terse_tokens"] or r["plain_tokens"] for r in per.values()),
                           "chosen": chosen},
        "terse_wins": sum(r["use"] == "terse" for r in per.values()),
        "per_skill": list(per.values()),
    }


def write_terse(path: Path, use: dict[str, str]) -> None:
    """Record each skill's A/B winner, keeping the file's header comments and layout."""
    text = path.read_text(encoding="utf-8")
    header = [line for line in text.splitlines() if line.startswith("#") or not line.strip()]
    header = header[: next((i for i, line in enumerate(text.splitlines()) if line.startswith("- ")), len(header))]
    quote = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'  # noqa: E731
    lines = list(header)
    for e in yaml.safe_load(text) or []:
        lines += [f"- skill: {e['skill']}", f"  source: {quote(str(e['source']))}", f"  terse: {quote(e['terse'])}"]
        if e["skill"] in use or e.get("use"):
            lines.append(f"  use: {use.get(e['skill'], e.get('use'))}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--terse", type=Path, help="terse descriptions file (default: the library's terse/descriptions.yml)")
    parser.add_argument("--backend", choices=["openai", "command"], required=True)
    parser.add_argument("--model", help="model name for the openai backend")
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--command", help="command line for the command backend")
    parser.add_argument("--cache", type=Path, default=Path(".ab-cache"), help="where answers are kept")
    parser.add_argument("--write", action="store_true", help="record the per-skill winner in the terse file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = content_root()
    terse_path = args.terse or root / "terse" / "descriptions.yml"
    skills = discover(root)
    known = {s.name for s in skills}
    terse = load_terse(terse_path)
    stale = [s.name for s in skills if s.name in terse and str(terse[s.name].get("source")) != description_hash(s.description)]
    if stale:
        print("error: terse forms are out of date for: " + ", ".join(stale), file=sys.stderr)
        return 2
    if args.backend == "openai":
        if not args.model:
            parser.error("--model is needed for the openai backend")
        identity = f"openai {args.base_url} {args.model}"
        ask = lambda p: ask_openai(p, args.base_url, args.model)  # noqa: E731
    else:
        if not args.command:
            parser.error("--command is needed for the command backend")
        identity = f"command {args.command}"
        args.cache.mkdir(parents=True, exist_ok=True)
        ask = lambda p: ask_command(p, args.command, args.cache.resolve())  # noqa: E731

    decide_items = decision_requests(root, known)
    decided = score(decide_items, run(decide_items, {"plain": listing(skills, None), "terse": listing(skills, terse)},
                                      ask, args.cache, identity), skills, terse)
    if args.write and decided["compared"] < MIN_ANSWERED * decided["requests"]:
        # Checked before the held-out phase, so a run that cannot be written costs no more calls.
        print(f"error: only {decided['compared']} of {decided['requests']} trigger and dev requests were answered "
              f"under both listings (plain {decided['accuracy']['plain']:.1%}, all terse "
              f"{decided['accuracy']['terse']:.1%} on those); nothing written", file=sys.stderr)
        return 1
    use = {r["skill"]: r["use"] for r in decided["per_skill"]}
    chosen = {name: entry for name, entry in terse.items() if use.get(name) == "terse"}
    measure_items = measure_requests(root, known)
    measured = score(measure_items, run(measure_items, {"plain": listing(skills, None), "chosen": listing(skills, chosen)},
                                        ask, args.cache, identity), skills, {})
    if args.write:
        write_terse(terse_path, use)
    result = {"decide": decided, "measure": {k: measured[k] for k in ("accuracy", "compared", "requests")},
              "listing_tokens": decided["listing_tokens"], "terse_wins": decided["terse_wins"]}
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    lt, d, m = result["listing_tokens"], decided, result["measure"]
    print(f"Decide: {d['compared']} of {d['requests']} trigger and dev requests answered under both listings; "
          f"plain {d['accuracy']['plain']:.1%}, all terse {d['accuracy']['terse']:.1%}")
    print(f"Terse wins for {d['terse_wins']} of {len(d['per_skill'])} skills")
    print(f"Measure (held-out, never used to decide): {m['compared']} of {m['requests']} answered; "
          f"plain {m['accuracy']['plain']:.1%}, chosen {m['accuracy']['chosen']:.1%}")
    print(f"Listing: plain ~{lt['plain']:,} tokens, all terse ~{lt['all_terse']:,}, chosen ~{lt['chosen']:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
