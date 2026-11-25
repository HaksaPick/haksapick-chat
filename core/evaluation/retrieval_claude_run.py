"""Explicitly authorized local Claude expansion comparison; never run paid in CI."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
import re
import subprocess
import sys

from app.llm.budget import LocalBudget, PINNED_MODEL
from app.notice.query_expansion_claude import ClaudeQueryExpander, PROMPT_SHA256
from app.schemas.dialogue import ConfirmedPreferences
from evaluation.notice_run import authorize
from evaluation.retrieval_public_run import load_public, evaluate_public, RESULTS


def evaluate(records, cases, expander):
    plans, generation = {}, []
    for i, case in enumerate(cases, 1):
        cid = case["case_id"]
        print(f"[query expansion] {i}/{len(cases)} {cid}", file=sys.stderr, flush=True)
        try:
            prefs = ConfirmedPreferences.model_validate({"conditions": case["conditions"]})
            plan, usage = expander.expand(prefs)
            plans[cid] = plan
            generation.append({"case_id": cid, "status": "ok",
                               "expansions": [p.model_dump(mode="json") for p in plan], **usage})
        except Exception:
            generation.append({"case_id": cid, "status": "error", "reason": "expansion_failed"})
    errors = sum(row["status"] != "ok" for row in generation)
    # No silent baseline fallback in model comparisons.
    comparison = evaluate_public(records, cases, extended=True,
                                 claude_plans=plans if not errors else None)
    return {"generation": generation, "errors": errors,
            "comparison_complete": not errors, **comparison}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["list", "run"])
    parser.add_argument("--engine", choices=["claude"], default="claude")
    parser.add_argument("--split", choices=["development", "holdout"], default="development")
    parser.add_argument("--review-sha", default="")
    parser.add_argument("--reviewer", default="")
    parser.add_argument("--confirm-reviewed", action="store_true")
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--budget-usd", type=Decimal)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    digest, records, cases = load_public(args.split)
    if args.command == "list":
        print(json.dumps({"dataset_sha256": digest, "cases": cases,
                          "notices": [r.notice.model_dump(mode="json") for r in records]},
                         ensure_ascii=False, indent=2))
        return 0
    try:
        authorize(args, digest)
        if not args.budget_usd.is_finite() or args.max_calls < len(cases):
            raise ValueError("insufficient_or_invalid_limits")
        if not args.out or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.out):
            raise ValueError("invalid_output_name")
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / (args.out + ".json")
        if path.exists():
            raise ValueError("output_already_exists")
        budget = LocalBudget(args.max_calls, int(args.budget_usd * 1_000_000))
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                         stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    result = evaluate(records, cases, ClaudeQueryExpander(budget=budget))
    report = {"dataset_sha256": digest, "code_commit": commit, "split": args.split,
              "source": "public_notice_excerpt", "gold_status": "draft",
              "reviewer": args.reviewer, "review_confirmed": True,
              "quality_status": "pending_human_relevance_and_alias_review",
              "model": PINNED_MODEL, "prompt_sha256": PROMPT_SHA256,
              "budget": budget.snapshot(), **result}
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"out": str(path), "errors": result["errors"],
                      "summary": report["original"]["summary"], "budget": report["budget"]},
                     ensure_ascii=False, indent=2))
    return 2 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
