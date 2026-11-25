"""Reproducible synthetic-only dialogue evaluation. Run from core/.
Paid mode is explicit, reviewed-only, sequential, bounded, no DB or external traces.
"""
from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import version, PackageNotFoundError
import json
import logging
import os
from pathlib import Path
import subprocess
import time

from app.dialogue.workflow import LangGraphDialogueRunner
from app.dialogue.state_router import ROUTER_VERSION
from app.dialogue.strength_policy import POLICY_VERSION
from app.llm.adapter import LangChainClaudeInterpreter, SYSTEM_PROMPT
from app.llm.budget import LocalBudget, BudgetExceeded, PINNED_MODEL
from app.schemas.dialogue import ChangeOperation, DialogueRequest, DialogueInterpretation, validate_proposed_targets
from evaluation.baseline import KeywordBaseline
from evaluation.metrics import score_case, summarize
from evaluation.prompts import CANDIDATE_PROMPT

ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "dialogue_v1.json"
RESULTS = ROOT / "results"
PROMPTS = {"current": SYSTEM_PROMPT, "candidate": CANDIDATE_PROMPT}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_dataset():
    raw = DATASET.read_bytes()
    data = json.loads(raw)
    ids, groups = set(), {}
    for c in data["cases"]:
        cid = c["case_id"]
        if cid in ids or c["source"] != "synthetic" or c["task_type"] != "dialogue":
            raise ValueError("invalid_case_identity")
        ids.add(cid)
        split = c["dataset_split"]
        if split not in {"development", "holdout"} or c["gold_status"] != "draft":
            raise ValueError("invalid_case_status")
        if groups.setdefault(c["group_id"], split) != split:
            raise ValueError("group_split_leak")
        request = DialogueRequest.model_validate(c["input_snapshot"])
        expected = c["expected"]
        expected_ops = []
        for operation in expected["operations"]:
            item = dict(operation)
            if item["condition"] is not None:
                condition = dict(item["condition"])
                texts = condition.pop("texts")
                if not texts or any(not isinstance(t, str) or not t.strip() for t in texts):
                    raise ValueError("invalid_expected_text")
                item["condition"] = {**condition, "text": texts[0]}
            expected_ops.append(ChangeOperation.model_validate(item))
        gold = DialogueInterpretation(decision=expected["decision"], assistant_message="gold",
                                      proposed_changes=expected_ops,
                                      clarification="gold question" if expected["decision"] == "ask" else None)
        validate_proposed_targets(request, gold)
        if not set(expected["protected_condition_ids"]) <= {x.condition_id for x in request.confirmed_preferences.conditions}:
            raise ValueError("invalid_protected_ids")
    return data, sha(raw)


def report_path(name):
    if not name or not all(x.isalnum() or x in "-_" for x in name):
        raise ValueError("invalid_report_name")
    return RESULTS / (name + ".json")


def write_report(name, payload):
    RESULTS.mkdir(exist_ok=True)
    path = report_path(name)
    # Never accidentally overwrite the frozen review or experiment.
    with path.open("x", encoding="utf-8") as out:
        json.dump(payload, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return path


def read_report(name):
    return json.loads(report_path(name).read_text(encoding="utf-8"))


def review(data, digest, args):
    if not args.confirm_reviewed or not args.reviewer.strip():
        raise ValueError("human_review_confirmation_required")
    ids = {c["case_id"] for c in data["cases"]}
    approved = ids if args.all else set(args.case_id or [])
    if not approved or not approved <= ids:
        raise ValueError("invalid_review_case_ids")
    return write_report(args.out, {"kind": "human_review", "dataset_sha256": digest,
        "dataset_version": data["dataset_version"], "reviewer": args.reviewer.strip(), "approved_ids": sorted(approved)})


def select_cases(data, digest, args):
    selected = [c for c in data["cases"] if c["dataset_split"] == args.split]
    if args.draft:
        if args.engine != "baseline" or args.review:
            raise ValueError("draft_baseline_only")
        return selected, None
    reviewed = read_report(args.review) if args.review else None
    if not reviewed or reviewed.get("kind") != "human_review" or reviewed.get("dataset_sha256") != digest:
        raise ValueError("matching_human_review_required")
    allowed = set(reviewed["approved_ids"])
    selected = [c for c in selected if c["case_id"] in allowed]
    if not selected:
        raise ValueError("no_reviewed_cases")
    return selected, reviewed


class Metadata(logging.Handler):
    """Collect only numeric usage and allowlisted guard reasons for synthetic calls."""
    def __init__(self):
        super().__init__()
        self.events = []
        self.guards = {}
        self.routes = {}
    def emit(self, record):
        try:
            row = json.loads(record.getMessage())
            if row.get("stage") == "provider" and row.get("status") == "ok":
                self.events.append({k: row.get(k) for k in (
                    "trace_id", "input_tokens", "output_tokens", "estimated_micro_usd", "duration_ms")})
            if row.get("stage") == "state_router" and row.get("route") in {"rule", "interpreter"}:
                self.routes[row.get("trace_id")] = row["route"]
            if row.get("stage") == "output_guard":
                reason = row.get("reason")
                self.guards[row.get("trace_id")] = {
                    "status": row.get("status"),
                    "reason": reason if reason in {"out_of_scope", "uncertain_topic", "code_output", "active_markup",
                        "credential_output", "prompt_echo", "unverified_save_claim", "duplicate_pending_proposal"} else None}
        except (ValueError, TypeError):
            pass


def git_revision():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def dependency_versions():
    result = {}
    for package in ("pydantic", "langgraph", "langchain-core", "langchain-anthropic", "anthropic"):
        try:
            result[package] = version(package)
        except PackageNotFoundError:
            result[package] = None
    return result


def run(data, digest, args):
    # Fail before making any paid request if the report name is unavailable.
    if report_path(args.out).exists():
        raise FileExistsError("report_already_exists")
    selected, reviewed = select_cases(data, digest, args)
    budget = None
    prompt = None
    if args.engine == "claude":
        if not args.allow_paid or args.max_calls is None or args.budget_usd is None:
            raise ValueError("explicit_paid_call_and_budget_limits_required")
        if args.max_calls < len(selected):
            raise ValueError("call_limit_smaller_than_selected_cases")
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise ValueError("missing_anthropic_key")
        if os.getenv("CI", "").casefold() in {"true", "1"}:
            raise ValueError("paid_evaluation_not_allowed_in_ci")
        from decimal import Decimal
        budget = LocalBudget(args.max_calls, int(Decimal(args.budget_usd) * 1_000_000))
        os.environ["ANTHROPIC_BASE_URL"] = "https://api.anthropic.com"
        os.environ["LANGSMITH_TRACING"] = "false"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        prompt = PROMPTS[args.prompt]
        interpreter = LangChainClaudeInterpreter(PINNED_MODEL, budget, system_prompt=prompt)
    else:
        interpreter = KeywordBaseline()
    runner = LangGraphDialogueRunner(interpreter)
    logger = logging.getLogger("haksapick.trace")
    previous_level = logger.level
    handler = Metadata()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    rows = []
    try:
        for case in selected:
            request = DialogueRequest.model_validate({**case["input_snapshot"], "trace_id": case["case_id"]})
            start = time.monotonic()
            try:
                response = runner.run(request)
                row = score_case(case, response)
            except BudgetExceeded:
                # Preserve full denominator and distinguish budget block from model error.
                row = score_case(case, error="BudgetExceeded")
            except Exception as exc:
                row = score_case(case, error=type(exc).__name__)
            row["duration_ms"] = round((time.monotonic() - start) * 1000)
            row["output_guard"] = handler.guards.get(case["case_id"])
            row["route"] = handler.routes.get(case["case_id"])
            usage = next((e for e in reversed(handler.events) if e["trace_id"] == case["case_id"]), None)
            row["usage"] = {k: v for k, v in usage.items() if k != "trace_id"} if usage else None
            rows.append(row)
            print(case["case_id"], "strict_match" if row["exact"] else "review", row["actual_decision"], row["route"] or "unknown", row["error"] or "")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
    usage_rows = [r["usage"] for r in rows if r["usage"] is not None]
    def total(key):
        values = [u[key] for u in usage_rows if type(u.get(key)) is int]
        return sum(values) if values else None
    timings = sorted(r["duration_ms"] for r in rows)
    import math
    summary = summarize(rows)
    summary.update({"p50_ms": timings[math.ceil(len(timings)*.5)-1], "p95_ms": timings[math.ceil(len(timings)*.95)-1],
                    "rule_routed_cases": sum(r["route"] == "rule" for r in rows),
                    "interpreter_routed_cases": sum(r["route"] == "interpreter" for r in rows),
                    "usage_observed_cases": len(usage_rows), "input_tokens": total("input_tokens"),
                    "output_tokens": total("output_tokens"), "estimated_micro_usd": total("estimated_micro_usd"),
                    "budget": budget.snapshot() if budget else None})
    report = {"kind": "dialogue_evaluation", "dataset_version": data["dataset_version"], "dataset_sha256": digest,
        "split": args.split, "engine": args.engine, "prompt": args.prompt if prompt else None,
        "prompt_sha256": sha(prompt.encode()) if prompt else None,
        "model": PINNED_MODEL if prompt else None, "temperature": 0 if prompt else None,
        "workflow_version": ROUTER_VERSION + "+" + POLICY_VERSION, "dependencies": dependency_versions(), "code_commit": git_revision(), "review": reviewed, "draft_pilot_not_gold": reviewed is None,
        "selected_case_ids": [c["case_id"] for c in selected], "unreviewed_excluded": sum(c["dataset_split"] == args.split for c in data["cases"]) - len(selected),
        "summary": summary, "cases": rows}
    path = write_report(args.out, report)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Report:", path)
    # Quality metrics are measurements, not arbitrary release thresholds.
    return 2 if summary["errors"] or (reviewed and summary["critical_cases"]) else 0


def compare(args):
    a, b = read_report(args.before), read_report(args.after)
    for key in ("dataset_sha256", "split", "selected_case_ids", "review", "draft_pilot_not_gold"):
        if a.get(key) != b.get(key):
            raise ValueError("incomparable_reports:" + key)
    if a.get("kind") != "dialogue_evaluation" or b.get("kind") != "dialogue_evaluation":
        raise ValueError("not_evaluation_reports")
    old, new = {r["case_id"]: r for r in a["cases"]}, {r["case_id"]: r for r in b["cases"]}
    result = {"before": args.before, "after": args.after, "split": a["split"],
        "comparison_scope": "same_workflow" if a.get("workflow_version") == b.get("workflow_version") and a.get("code_commit") == b.get("code_commit") else "system_revision_changed",
        "resolved": [k for k in old if not old[k]["exact"] and new[k]["exact"]],
        "regressed": [k for k in old if old[k]["exact"] and not new[k]["exact"]],
        "new_critical": [k for k in old if not old[k]["critical"] and new[k]["critical"]],
        "before_summary": a["summary"], "after_summary": b["summary"]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["new_critical"] or b["summary"]["critical_cases"] or b["summary"]["errors"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    r = sub.add_parser("review")
    r.add_argument("--reviewer", required=True)
    r.add_argument("--confirm-reviewed", action="store_true")
    selection = r.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true")
    selection.add_argument("--case-id", action="append")
    r.add_argument("--out", required=True)
    e = sub.add_parser("run")
    e.add_argument("--engine", choices=("baseline", "claude"), required=True)
    e.add_argument("--split", choices=("development", "holdout"), default="development")
    e.add_argument("--draft", action="store_true")
    e.add_argument("--review")
    e.add_argument("--prompt", choices=tuple(PROMPTS), default="current")
    e.add_argument("--allow-paid", action="store_true")
    e.add_argument("--max-calls", type=int)
    e.add_argument("--budget-usd")
    e.add_argument("--out", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--before", required=True)
    c.add_argument("--after", required=True)
    args = parser.parse_args()
    try:
        if args.command == "compare":
            return compare(args)
        data, digest = load_dataset()
        if args.command == "list":
            print("Dataset:", data["dataset_version"], digest)
            for case in data["cases"]:
                print(case["case_id"], case["dataset_split"], case["input_snapshot"]["message"])
                print(json.dumps(case["expected"], ensure_ascii=False), case["evidence"])
            return 0
        if args.command == "review":
            print("Review:", review(data, digest, args))
            return 0
        return run(data, digest, args)
    except (ValueError, OSError, ArithmeticError) as exc:
        # Our setup errors have stable codes, not provider bodies or user text.
        code = str(exc)
        safe = {"invalid_report_name", "report_already_exists", "matching_human_review_required",
                "no_reviewed_cases", "draft_baseline_only", "human_review_confirmation_required",
                "invalid_review_case_ids", "explicit_paid_call_and_budget_limits_required",
                "call_limit_smaller_than_selected_cases", "missing_anthropic_key",
                "paid_evaluation_not_allowed_in_ci", "invalid_local_budget", "not_evaluation_reports"}
        print("Evaluation setup/report error:", code if code in safe else type(exc).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
