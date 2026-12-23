"""Audit every skill: what it costs, how well the router finds it, and which skills it is confused with.

    python tools/audit_skills.py                  # failing skills, overlap pairs and totals
    python tools/audit_skills.py --all            # every skill, not only the failing ones
    python tools/audit_skills.py --json

A skill passes when, on requests the router never learned from:
  - its out-of-sample trigger requests put it in the top three at least two times in three,
  - at most one of its near misses loads it, and
  - at least half of its dev-set requests put it in the top three (when it has any).
The held-out set is never read here: it measures, it never decides.
An overlap pair is two skills where a request meant for one went to the other; the count adds both directions.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from eval_router import evaluate, load_cases, load_heldout

from titrate.doctor import tokens
from titrate.router import build_index, candidates, discover, load_examples
from titrate.skills import content_root

MIN_TOP3 = 2 / 3
MAX_FALSE_FIRES = 1
MIN_DEV_TOP3 = 0.5


def audit(root: Path, dev: list[dict]) -> dict:
    skills = discover(root)
    trigger = evaluate(root, load_cases(root / "evals" / "triggers"))
    index = build_index(skills, load_examples(root))
    rows = {s.name: {"skill": s.name, "listing_tokens": tokens(f"- {s.name}: {s.description}"),
                     "should": 0, "hit": 0, "top3": 0, "false_fire": 0, "should_not": 0,
                     "dev": 0, "dev_top3": 0} for s in skills}
    # A pair counts whenever another skill ranks first for a request meant for this one, in both request sets.
    pairs: Counter = Counter()
    unknown = []

    for r in trigger["per_skill"]:
        rows[r["skill"]].update({k: r[k] for k in ("should", "hit", "top3", "false_fire", "should_not")})
        for other in r["ranked_first"]:
            pairs[tuple(sorted((r["skill"], other)))] += 1

    for e in dev:
        if e["expect"] == "none":
            continue
        if e["expect"] not in rows:
            unknown.append(e["expect"])
            continue
        best = [h.name for h in candidates(index, e["prompt"], 3)]
        row = rows[e["expect"]]
        row["dev"] += 1
        row["dev_top3"] += e["expect"] in best
        if best and best[0] != e["expect"]:
            pairs[tuple(sorted((e["expect"], best[0])))] += 1

    for row in rows.values():
        reasons = []
        if row["should"] == 0:
            reasons.append("no trigger cases")
        elif row["top3"] < MIN_TOP3 * row["should"]:
            reasons.append(f"top-3 {row['top3']}/{row['should']}")
        if row["false_fire"] > MAX_FALSE_FIRES:
            reasons.append(f"false fires {row['false_fire']}/{row['should_not']}")
        if row["dev"] and row["dev_top3"] < MIN_DEV_TOP3 * row["dev"]:
            reasons.append(f"dev top-3 {row['dev_top3']}/{row['dev']}")
        row["passes"] = not reasons
        row["reasons"] = reasons

    ordered = sorted(rows.values(), key=lambda r: (r["passes"], r["top3"] / max(1, r["should"]), r["skill"]))
    return {
        "skills": len(rows),
        "passing": sum(r["passes"] for r in ordered),
        "listing_tokens": sum(r["listing_tokens"] for r in ordered),
        "per_skill": ordered,
        "overlaps": [{"skills": list(p), "confusions": n} for p, n in pairs.most_common()],
        "dev_unknown_skills": sorted(set(unknown)),
    }


def render(result: dict, show_all: bool, top_pairs: int) -> str:
    lines = [f"{result['passing']} of {result['skills']} skills pass; listing every skill costs "
             f"~{result['listing_tokens']:,} tokens"]
    shown = result["per_skill"] if show_all else [r for r in result["per_skill"] if not r["passes"]]
    if shown:
        lines += ["", f"{'skill':<40} {'tokens':>6}  {'top-3':>5}  {'hint':>5}  {'dev':>8}  why"]
        for r in shown:
            held = f"{r['dev_top3']}/{r['dev']}" if r["dev"] else "-"
            lines.append(f"{r['skill']:<40} {r['listing_tokens']:>6}  {r['top3']:>2}/{r['should']:<2}  "
                         f"{r['hit']:>2}/{r['should']:<2}  {held:>8}  {', '.join(r['reasons']) or 'pass'}")
    if result["overlaps"] and top_pairs:
        lines += ["", "Most confused pairs (requests meant for one that went to the other):"]
        for o in result["overlaps"][:top_pairs]:
            lines.append(f"  {o['confusions']:>3}  {o['skills'][0]} / {o['skills'][1]}")
    if result["dev_unknown_skills"]:
        lines += ["", "Dev requests name skills that do not exist: " + ", ".join(result["dev_unknown_skills"])]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dev", type=Path, help="dev set folder (default: the library's evals/dev)")
    parser.add_argument("--all", action="store_true", help="list every skill, not only the failing ones")
    parser.add_argument("--pairs", type=int, default=15, help="how many overlap pairs to list")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = parser.parse_args(argv)
    root = content_root()
    if not (root / "evals" / "triggers").is_dir():
        print(f"error: no trigger cases under {root}", file=sys.stderr)
        return 2
    if args.dev and not args.dev.exists():
        print(f"error: no dev requests at {args.dev}", file=sys.stderr)
        return 2
    dev_dir = args.dev or root / "evals" / "dev"
    result = audit(root, load_heldout(dev_dir) if dev_dir.exists() else [])
    print(json.dumps(result, indent=2) if args.json else render(result, args.all, args.pairs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
