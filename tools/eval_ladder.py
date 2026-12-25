"""Measure the model ladder on chores with checkable answers, against the model your [ladder] settings name.

    python tools/eval_ladder.py           # pass rate and tokens
    python tools/eval_ladder.py --json

Each chore's files are written to a temporary folder and handed to the cheaper model, as `titrate chore` does. The
saving counted is the file text your main model did not have to read, less the answer it reads instead. Chores run
here are not added to your own ledger.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import yaml

from titrate import ladder
from titrate.doctor import tokens

CHORES = Path(__file__).resolve().parent.parent / "tests" / "data" / "ladder_eval" / "chores.yml"


def passes(answer: str, chore: dict) -> bool:
    """Every `contains` pattern and no `absent` one; patterns are regular expressions, matched ignoring case."""
    return all(re.search(c, answer, re.IGNORECASE) for c in chore.get("contains", [])) and not any(
        re.search(a, answer, re.IGNORECASE) for a in chore.get("absent", []))


def evaluate(chores: list[dict]) -> dict:
    counting, ladder._count = ladder._count, lambda *args: None   # an evaluation is not your work
    try:
        return _evaluate(chores)
    finally:
        ladder._count = counting


def _evaluate(chores: list[dict]) -> dict:
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        for i, chore in enumerate(chores):
            paths = []
            for name, text in chore["files"].items():
                path = Path(folder) / f"{i}-{name}"
                path.write_text(text, encoding="utf-8")
                paths.append(str(path))
            try:
                result = ladder.chore(chore["task"], files=paths)
                answer, error = result["answer"], ""
            except ladder.LadderError as exc:
                result, answer, error = {}, "", str(exc)
            file_tokens = sum(tokens(t) for t in chore["files"].values())
            rows.append({"task": chore["task"], "passed": not error and passes(answer, chore), "answer": answer,
                         "error": error, "file_tokens": file_tokens, "answer_tokens": tokens(answer),
                         "prompt_tokens": result.get("prompt_tokens", 0),
                         "completion_tokens": result.get("completion_tokens", 0)})
    done = [r for r in rows if not r["error"]]
    return {"model": (ladder.config()[0] or {}).get("model"), "chores": len(rows),
            "passed": sum(r["passed"] for r in rows), "errors": len(rows) - len(done),
            "saved_tokens": sum(r["file_tokens"] - r["answer_tokens"] for r in done), "rows": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print every chore's result as JSON")
    args = parser.parse_args(argv)
    cfg, problem = ladder.config()
    if cfg is None:
        print(f"error: {problem or 'add a [ladder] table to your settings first'}", file=sys.stderr)
        return 2
    result = evaluate(yaml.safe_load(CHORES.read_text(encoding="utf-8")))
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    for r in result["rows"]:
        print(f"{'pass' if r['passed'] else 'FAIL'}  {r['task'][:70]}" + (f"  ({r['error']})" if r["error"] else ""))
    print(f"\n{result['model']}: {result['passed']} of {result['chores']} chores right, {result['errors']} errors; "
          f"about {result['saved_tokens']} tokens of file text your main model did not read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
