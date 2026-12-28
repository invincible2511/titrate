"""Measure how accurately Burette, the router, loads skills.

Uses the trigger cases in ai-skills-library (evals/triggers/<skill>.yml: should_trigger and should_not_trigger)
and, when given, a held-out set of requests the router was never tuned on.

    python tools/eval_router.py                       # out-of-sample figures from the library's trigger cases
    python tools/eval_router.py --heldout path        # held-out file or folder of {prompt, expect} entries
    python tools/eval_router.py --json

The trigger cases' should_trigger requests are also the router's example vocabulary, so routing them as they are
only shows memorisation. The out-of-sample figures hide each request from the index before routing it:
  recall     share of requests that got the right skill as an automatic hint
  precision  share of automatic hints that were right
  top-3      share where the right skill is among the three best candidates (the find_skill path)
  shown      share whose hint, or else line of possible skills, names the right skill: what the hook adds
False fire is the share of near misses (should_not_trigger) that loaded the skill anyway.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from titrate.router import build_index, candidates, discover, load_examples, route, suggest
from titrate.skills import content_root


def load_cases(folder: Path) -> list[dict]:
    cases = []
    for path in sorted(folder.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        cases.append({
            "skill": data.get("skill") or path.stem,
            "should": [str(p) for p in data.get("should_trigger") or []],
            "should_not": [str(p) for p in data.get("should_not_trigger") or []],
        })
    return cases


def share(a: int, b: int) -> float:
    return round(a / b, 3) if b else 0.0


def evaluate(root: Path, cases: list[dict]) -> dict:
    """Out-of-sample: round k hides every skill's k-th example from the index, then routes those hidden requests."""
    skills = discover(root)
    examples = load_examples(root)
    known = {s.name for s in skills}
    cases = [c for c in cases if c["skill"] in known]
    rounds = max((len(c["should"]) for c in cases), default=0)
    total = hit = fired = top3 = 0
    per_skill = {c["skill"]: {"skill": c["skill"], "should": 0, "hit": 0, "top3": 0, "should_not": len(c["should_not"]),
                              "false_fire": 0, "missed": [], "ranked_first": []} for c in cases}
    for k in range(rounds):
        hidden = {c["skill"]: c["should"][k] for c in cases if k < len(c["should"])}
        index = build_index(skills, {n: [e for e in ex if e != hidden.get(n)] for n, ex in examples.items()})
        for name, prompt in hidden.items():
            got = [h.name for h in route(index, prompt)]
            best = [h.name for h in candidates(index, prompt, 3)]
            row = per_skill[name]
            row["should"] += 1
            total += 1
            fired += bool(got)
            if name in got:
                hit += 1
                row["hit"] += 1
            else:
                row["missed"].append({"prompt": prompt, "got": got})
            if best and best[0] != name:
                row["ranked_first"].append(best[0])
            if name in best:
                top3 += 1
                row["top3"] += 1
    full = build_index(skills, examples)
    near = false_fire = named = 0
    for c in cases:
        for prompt in c["should_not"]:
            near += 1
            found, hint = suggest(full, prompt)
            if c["skill"] not in [h.name for h in found]:
                continue
            named += 1
            if hint:
                false_fire += 1
                per_skill[c["skill"]]["false_fire"] += 1
    return {
        "skills_with_cases": len(cases),
        "skills_without_cases": sorted(known - {c["skill"] for c in cases}),
        "recall": share(hit, total),
        "precision": share(hit, fired),
        "top3": share(top3, total),
        "false_fire_rate": share(false_fire, near),
        "near_misses_named": share(named, near),
        "totals": {"requests": total, "hit": hit, "fired": fired, "top3": top3, "near_misses": near,
                   "false_fire": false_fire},
        "per_skill": list(per_skill.values()),
    }


def load_heldout(path: Path) -> list[dict]:
    entries = []
    for file in sorted(path.glob("*.yml")) if path.is_dir() else [path]:
        data = yaml.safe_load(file.read_text(encoding="utf-8"))
        for e in data if isinstance(data, list) else []:
            if isinstance(e, dict) and isinstance(e.get("prompt"), str) and isinstance(e.get("expect"), str):
                entries.append({"prompt": e["prompt"], "expect": e["expect"]})
    return entries


def evaluate_heldout(index: dict, entries: list[dict]) -> dict:
    """Requests the router never saw while tuning, each with the expected skill or `none`."""
    skill = none = hit = fired = top3 = fired_on_none = shown = lines = lines_on_none = 0
    for e in entries:
        found, hint = suggest(index, e["prompt"])
        line = [h.name for h in found]
        got = line if hint else []
        if e["expect"] == "none":
            none += 1
            lines_on_none += bool(line)
            fired_on_none += bool(got)
            continue
        skill += 1
        fired += bool(got)
        hit += e["expect"] in got
        lines += bool(line)
        shown += e["expect"] in line
        top3 += e["expect"] in [h.name for h in candidates(index, e["prompt"], 3)]
    return {
        "requests_needing_a_skill": skill,
        "requests_needing_none": none,
        "recall": share(hit, skill),
        "precision": share(hit, fired),
        "top3": share(top3, skill),
        "fired_on_no_skill_requests": share(fired_on_none, none),
        "shown": share(shown, skill),
        "shown_precision": share(shown, lines),
        "shown_on_no_skill_requests": share(lines_on_none, none),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--heldout", type=Path, help="held-out file or folder of {prompt, expect} entries")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    parser.add_argument("--worst", type=int, default=10, help="how many weakest skills to list")
    args = parser.parse_args(argv)
    root = content_root()
    if args.heldout:
        result = evaluate_heldout(build_index(discover(root), load_examples(root)), load_heldout(args.heldout))
        if args.json:
            print(json.dumps(result, indent=2))
            return 0
        print(f"Held-out: {result['requests_needing_a_skill']} requests needing a skill, "
              f"{result['requests_needing_none']} needing none")
        print(f"Recall:     {result['recall']:.1%}  (right skill as an automatic hint)")
        print(f"Precision:  {result['precision']:.1%}  (automatic hints that were right)")
        print(f"Top-3:      {result['top3']:.1%}  (right skill among the three best candidates)")
        print(f"Fired on no-skill requests: {result['fired_on_no_skill_requests']:.1%}")
        print(f"Shown:      {result['shown']:.1%}  (right skill in the hint or in the line of possible skills)")
        print(f"  right when anything is shown: {result['shown_precision']:.1%}")
        print(f"  anything shown on no-skill requests: {result['shown_on_no_skill_requests']:.1%}")
        return 0

    triggers = root.joinpath("evals", "triggers")
    if not triggers.is_dir():
        print(f"error: no trigger cases at {triggers}", file=sys.stderr)
        return 2
    result = evaluate(root, load_cases(triggers))
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    t = result["totals"]
    print(f"Out-of-sample on {result['skills_with_cases']} skills ({t['requests']} hidden requests)")
    print(f"Recall:     {result['recall']:.1%}  (right skill as an automatic hint)")
    print(f"Precision:  {result['precision']:.1%}  ({t['hit']} of {t['fired']} automatic hints were right)")
    print(f"Top-3:      {result['top3']:.1%}  (right skill among the three best candidates)")
    print(f"False fire: {result['false_fire_rate']:.1%}  ({t['false_fire']}/{t['near_misses']} near misses loaded it)")
    print(f"Named:      {result['near_misses_named']:.1%}  (near misses that a hint or a line of possible skills named)")
    if args.worst:
        weakest = sorted(result["per_skill"], key=lambda r: (r["hit"] / max(1, r["should"]), -r["false_fire"]))
        print(f"\nWeakest {args.worst}:")
        for r in weakest[: args.worst]:
            print(f"  {r['skill']:<40} recall {r['hit']}/{r['should']}  false fires {r['false_fire']}/{r['should_not']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
