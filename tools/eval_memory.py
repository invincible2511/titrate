"""Measure how well memory recall and memory_search point to the right notes.

Uses the independent set in tests/data/memory_eval/ (120 notes, 150 prompts, written blind and never used for
tuning). The notes are copied, as global notes, into a throwaway store in a temporary folder; settings, cache and
home point there too, so this machine's Titrate and notes are never read or changed.

    python tools/eval_memory.py
    python tools/eval_memory.py --json

Recall goes through the Claude Code hook as it runs, each prompt in a fresh session:
  precision  share of pointers shown that were expected (over all 150 prompts)
  recall     share of expected notes that got a pointer
  fire rate  share of the prompts that should match nothing that got any pointer anyway
The hook's 150 ms budget is lifted (to BUDGET_SECONDS) so a slow or busy machine cannot drop pointers and change the
figures; the report shows how long each hook call took, against the real budget.

Search calls memory_search as an AI tool does (the MCP server's method, default limit). project_dir is left out: every
note is global, so it would add only an empty project namespace, and it costs two git runs a call on Windows.
  hit@3      share of prompts with an expected note among the first three results
  MRR        mean of 1 / rank of the first expected note (0 when none is returned)
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import yaml

SET = Path(__file__).resolve().parent.parent / "tests" / "data" / "memory_eval"
BUDGET_SECONDS = 5.0
POINTER = re.compile(r"^\[memory\] (\S+): ")
USER_VARS = ("APPDATA", "XDG_CONFIG_HOME", "LOCALAPPDATA", "XDG_CACHE_HOME", "HOME", "USERPROFILE")


def load_queries(folder: Path) -> list[dict]:
    data = yaml.safe_load((folder / "queries.yml").read_text(encoding="utf-8"))
    return [{"prompt": str(e["prompt"]), "expect": [str(s) for s in e.get("expect") or []]} for e in data]


def slug(nid: str) -> str:
    return nid.rsplit("/", 1)[-1].removesuffix(".md")


def share(a: int, b: int) -> float:
    return round(a / b, 3) if b else 0.0


@contextlib.contextmanager
def isolated(base: Path):
    """Settings, cache and home in base, restored afterwards."""
    saved = {v: os.environ.get(v) for v in USER_VARS}
    try:
        for var in ("APPDATA", "XDG_CONFIG_HOME"):
            os.environ[var] = str(base / "config")
        for var in ("LOCALAPPDATA", "XDG_CACHE_HOME"):
            os.environ[var] = str(base / "cache")
        for var in ("HOME", "USERPROFILE"):
            os.environ[var] = str(base / "home")
        yield
    finally:
        for var, value in saved.items():
            if value is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = value


@contextlib.contextmanager
def hook_without_router(budget: float):
    """Skill hints are not measured here; without them the hook builds no router index and only recall runs."""
    from titrate import hooks

    saved = hooks.load_index, hooks.route, hooks.RECALL_SECONDS
    hooks.load_index, hooks.route, hooks.RECALL_SECONDS = (lambda cache=None, packs=None: None), (lambda i, p: []), budget
    try:
        yield hooks
    finally:
        hooks.load_index, hooks.route, hooks.RECALL_SECONDS = saved


def build_store(base: Path, notes: Path):
    """Memory on, recall on (the default), every note of the set in the global namespace, index built."""
    from titrate.config import settings_path
    from titrate.memory import settings
    from titrate.memory.api import Memory

    data = base / "data"
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text(f"[memory]\nenabled = true\ndata_dir = '{data}'\nmin_free_gb = 0\nwarn_free_gb = 0\n",
                               encoding="utf-8")
    cfg = settings.load()
    folder = cfg.write_dir(settings.GLOBAL)
    folder.mkdir(parents=True, exist_ok=True)
    for note in sorted(notes.glob("*.md")):
        shutil.copyfile(note, folder / note.name)
    mem = Memory(cfg)
    try:
        mem.store.refresh(force=True)
        indexed = mem.store.counts([settings.GLOBAL]).get(settings.GLOBAL, 0)
    finally:
        mem.close()
    return cfg, indexed


def run_recall(hooks, queries: list[dict], folder: Path, cache: Path) -> list[dict]:
    rows = []
    for i, q in enumerate(queries):
        stdin = json.dumps({"prompt": q["prompt"], "session_id": f"eval-{i}", "cwd": str(folder)})
        started = time.perf_counter()
        out = hooks.claude_code(stdin, cache=cache)
        ms = (time.perf_counter() - started) * 1000
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""
        got = [slug(m.group(1)) for line in text.splitlines() if (m := POINTER.match(line))]
        rows.append({**q, "pointed": got, "ms": round(ms, 1)})
    return rows


def run_search(cfg, queries: list[dict]) -> list[dict]:
    from titrate.memory.api import ServerMemory

    server = ServerMemory(cfg)
    try:
        return [{**q, "results": [slug(r["id"]) for r in server.search(q["prompt"])["results"]]}
                for q in queries if q["expect"]]
    finally:
        server.close()


def score_recall(rows: list[dict]) -> dict:
    hit_rows = [r for r in rows if r["expect"]]
    none_rows = [r for r in rows if not r["expect"]]
    shown = sum(len(r["pointed"]) for r in rows)
    right = sum(len(set(r["pointed"]) & set(r["expect"])) for r in rows)
    expected = sum(len(r["expect"]) for r in hit_rows)
    any_right = sum(bool(set(r["pointed"]) & set(r["expect"])) for r in hit_rows)
    fired = sum(bool(r["pointed"]) for r in none_rows)
    ms = [r["ms"] for r in rows]
    wrong = Counter(s for r in rows for s in r["pointed"] if s not in r["expect"])
    return {
        "precision": share(right, shown),
        "recall": share(right, expected),
        "queries_with_expected_pointer": share(any_right, len(hit_rows)),
        "fire_rate_no_hit": share(fired, len(none_rows)),
        "totals": {"queries": len(rows), "hit_queries": len(hit_rows), "no_hit_queries": len(none_rows),
                   "pointers_shown": shown, "pointers_right": right, "expected_notes": expected,
                   "queries_with_expected_pointer": any_right, "hit_queries_with_any_pointer":
                   sum(bool(r["pointed"]) for r in hit_rows), "no_hit_queries_fired": fired},
        "hook_ms": {"median": round(statistics.median(ms), 1), "max": round(max(ms), 1),
                    "over_150": sum(m > 150 for m in ms)},
        "wrong_pointers": [{"prompt": r["prompt"], "expect": r["expect"], "pointed": r["pointed"]}
                           for r in rows if set(r["pointed"]) - set(r["expect"])],
        "wrong_notes": wrong.most_common(),
        "missed": [{"prompt": r["prompt"], "expect": r["expect"], "pointed": r["pointed"]}
                   for r in hit_rows if not set(r["pointed"]) & set(r["expect"])],
    }


def score_search(rows: list[dict]) -> dict:
    top3 = rr = 0.0
    misses = []
    for r in rows:
        ranks = [i for i, s in enumerate(r["results"], 1) if s in r["expect"]]
        top3 += bool(ranks and ranks[0] <= 3)
        rr += 1 / ranks[0] if ranks else 0.0
        if not ranks or ranks[0] > 3:
            misses.append({"prompt": r["prompt"], "expect": r["expect"], "top3": r["results"][:3],
                           "rank": ranks[0] if ranks else None})
    return {"hit_at_3": share(int(top3), len(rows)), "mrr": round(rr / len(rows), 3) if rows else 0.0,
            "queries": len(rows), "misses": misses}


def evaluate(folder: Path = SET, budget: float = BUDGET_SECONDS) -> dict:
    queries = load_queries(folder)
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="titrate-memory-eval-", ignore_cleanup_errors=True) as tmp:
        base = Path(tmp)
        with isolated(base):
            cfg, indexed = build_store(base, folder / "notes")
            # the session's folder, under the (temporary) home, where the walk up for a .git stops: so no
            # repository above the temporary folder can change the project, and only global notes apply
            work = base / "home" / "work"
            work.mkdir(parents=True)
            with hook_without_router(budget) as hooks:
                recall_rows = run_recall(hooks, queries, work, base / "cache" / "hook")
            search_rows = run_search(cfg, queries)
    return {"notes": indexed, "budget_seconds": budget, "recall": score_recall(recall_rows),
            "search": score_search(search_rows), "seconds": round(time.perf_counter() - started, 2)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", type=Path, default=SET, help="folder with notes/ and queries.yml")
    parser.add_argument("--budget", type=float, default=BUDGET_SECONDS,
                        help="hook recall budget in seconds (the hook itself uses 0.15)")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    parser.add_argument("--worst", type=int, default=10, help="how many wrong pointers and misses to list")
    args = parser.parse_args(argv)
    result = evaluate(args.set, args.budget)
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    rc, se = result["recall"], result["search"]
    t, ms = rc["totals"], rc["hook_ms"]
    print(f"{result['notes']} notes, {t['hit_queries']} prompts that should match, {t['no_hit_queries']} that should "
          f"not ({result['seconds']} s)")
    print(f"Recall (hook)  precision {rc['precision']:.1%}  ({t['pointers_right']} of {t['pointers_shown']} pointers "
          f"were expected)")
    print(f"               recall    {rc['recall']:.1%}  ({t['pointers_right']} of {t['expected_notes']} expected "
          f"notes pointed to)")
    print(f"               prompts with an expected pointer {rc['queries_with_expected_pointer']:.1%}  "
          f"({t['queries_with_expected_pointer']}/{t['hit_queries']})")
    print(f"               fire rate {rc['fire_rate_no_hit']:.1%}  ({t['no_hit_queries_fired']}/{t['no_hit_queries']}"
          f" prompts that should match nothing got a pointer)")
    print(f"               hook time median {ms['median']} ms, max {ms['max']} ms, {ms['over_150']} over 150 ms "
          f"(budget lifted to {result['budget_seconds']} s)")
    print(f"Search (MCP)   hit@3 {se['hit_at_3']:.1%}  MRR {se['mrr']:.3f}  ({se['queries']} prompts)")
    if args.worst:
        print(f"\nWrong pointers ({len(rc['wrong_pointers'])} prompts):")
        for r in rc["wrong_pointers"][: args.worst]:
            print(f"  {r['prompt'][:70]!r}  expect {r['expect'] or '-'}  got {r['pointed']}")
        print(f"\nSearch misses outside the top 3 ({len(se['misses'])}):")
        for r in se["misses"][: args.worst]:
            print(f"  {r['prompt'][:70]!r}  expect {r['expect']}  rank {r['rank']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
