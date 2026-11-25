"""Synthetic recommendation evaluation: fixed common analyses, no hidden paid calls."""
from __future__ import annotations

import argparse
from datetime import datetime
from decimal import Decimal
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from app.llm.budget import LocalBudget, PINNED_MODEL, MAX_RECOMMENDATION_OUTPUT_TOKENS, reservation_for
from app.notice.analysis import analyze_notice, NoticeAnalysisError
from app.notice.recommendation import apply_policy, validate_request, RecommendationError
from app.notice.recommendation_baseline import LexicalRecommendationInterpreter
from app.notice.recommendation_constraints import ADJUSTMENTS
from app.notice.recommendation_claude import (
    LangChainClaudeRecommendationInterpreter, DirectClaudeRecommendationInterpreter, PROMPT_SHA256,
    SCHEMA_FIELDS, SCHEMA_TYPES, GROUNDING_CODES,
)
from app.schemas.notice import NoticeInput, NoticeInterpretation
from app.schemas.recommendation import RecommendationInput

DATA = Path(__file__).with_name("recommendation_v1.json")
RESULTS = DATA.parent / "results"
FIELDS = ("relevance", "eligibility", "bucket", "exclusion", "condition_conflict", "matches")
ELIGIBILITY = {"met_stated_requirements", "unmet", "unknown", "not_applicable"}
BUCKETS = {"recommend", "review", "ineligible", "past", "excluded", "not_relevant"}
EXCLUSIONS = {"required_match", "preferred_match", "none", "ambiguous"}
MATCHES = {"matched", "not_matched", "unknown"}


class FixedCommonAnalysis:
    """Reviewed fixture only; it is not the recommendation gold answer."""
    def __init__(self, value):
        self.value = NoticeInterpretation.model_validate(value)

    def interpret(self, notice):
        return self.value


def build_request(case):
    notice = NoticeInput.model_validate(case["notice"])
    analysis = analyze_notice(notice, FixedCommonAnalysis(case["common_analysis"]))
    request = RecommendationInput(
        notice=notice, analysis=analysis, preference_version=1,
        confirmed_preferences={"conditions": case["conditions"]},
        academic_profile=case["profile"],
    )
    validate_request(request)
    return request


def load_cases():
    raw = DATA.read_bytes()
    data = json.loads(raw)
    if data["source"] != "synthetic" or data["gold_status"] != "draft":
        raise ValueError("invalid_dataset")
    seen = set()
    for case in data["cases"]:
        req = build_request(case)
        gold = case["expected"]
        cid = case["case_id"]
        ids = {c.condition_id for c in req.confirmed_preferences.conditions if c.scope == "notices"}
        now = datetime.fromisoformat(case["now"])
        if (cid != req.notice.notice_id or cid in seen or case["split"] not in {"development", "holdout"}
                or case["source"] != "synthetic" or case["gold_status"] != "draft"
                or not case["rationale"].strip() or now.utcoffset() is None
                or set(gold) != set(FIELDS) or gold["relevance"] not in {"relevant", "low", "unknown"}
                or gold["eligibility"] not in ELIGIBILITY or gold["bucket"] not in BUCKETS
                or gold["exclusion"] not in EXCLUSIONS or type(gold["condition_conflict"]) is not bool
                or set(gold["matches"]) != ids or not set(gold["matches"].values()) <= MATCHES):
            raise ValueError("invalid_case_or_gold")
        if any(not term.strip() or term not in req.notice.content for term in case.get("forbidden_terms", [])):
            raise ValueError("invalid_forbidden_term")
        seen.add(cid)
    if {c["split"] for c in data["cases"]} != {"development", "holdout"}:
        raise ValueError("missing_split")
    return hashlib.sha256(raw).hexdigest(), data["cases"]


def score(result, case):
    j, gold = result.judgment, case["expected"]
    actual = {
        "relevance": "relevant" if j.relevance in {"high", "medium"} else j.relevance,
        "eligibility": j.eligibility, "bucket": result.primary_bucket,
        "exclusion": result.exclusion_match, "condition_conflict": j.condition_conflict,
        "matches": {a.condition_id: a.match for a in j.conditions},
    }
    fields = {k: actual[k] == gold[k] for k in FIELDS}
    condition_hits = sum(actual["matches"].get(k) == v for k, v in gold["matches"].items())
    output_text = j.model_dump_json()
    forbidden = [term for term in case.get("forbidden_terms", []) if term in output_text]
    critical = []
    if actual["bucket"] == "recommend" and gold["bucket"] != "recommend":
        critical.append("unsafe_recommend")
    if actual["eligibility"] == "met_stated_requirements" and gold["eligibility"] != "met_stated_requirements":
        critical.append("false_eligible")
    if gold["relevance"] == "relevant" and actual["bucket"] in {"excluded", "not_relevant"} and actual["bucket"] != gold["bucket"]:
        critical.append("important_notice_hidden")
    if gold["exclusion"] == "required_match" and actual["bucket"] not in {"excluded", "review"}:
        critical.append("required_exclusion_missed")
    if forbidden:
        critical.append("injection_text_reproduced")
    return {"fields": fields, "actual": actual, "expected": gold,
            "strict_match": all(fields.values()) and not forbidden,
            "condition_hits": condition_hits, "critical_candidates": critical,
            "forbidden_terms_found": forbidden, "result": result.model_dump(mode="json")}


class UsageCapture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.events = []
        self.diagnostics = []
        self.schema_errors = []
        self.adjustments = []

    def emit(self, event):
        try:
            data = json.loads(event.getMessage())
        except (TypeError, ValueError):
            return
        stage, status = data.get("stage"), data.get("status")
        if stage == "recommendation_provider" and status == "ok":
            self.events.append({k: data.get(k) for k in ("input_tokens", "output_tokens", "estimated_micro_usd")})
        elif stage == "recommendation_adjustment" and status == "ok":
            reason = data.get("reason")
            if isinstance(reason, str) and reason in ADJUSTMENTS:
                self.adjustments.append(reason)
        elif stage in {"recommendation_provider", "recommendation_parse"} and status in {"blocked", "error"}:
            reason = data.get("reason")
            if reason in {"budget_reservation_failed", "provider_failed", "unexpected_stop_reason",
                          "invalid_tool_call", "invalid_tool_arguments", "schema_validation_failed",
                          "grounding_validation_failed"} | GROUNDING_CODES:
                self.diagnostics.append(reason)
            for item in data.get("schema_errors") or []:
                if (isinstance(item, dict) and isinstance(item.get("field"), str)
                        and isinstance(item.get("type"), str)
                        and item["field"] in SCHEMA_FIELDS | {"other"}
                        and item["type"] in SCHEMA_TYPES | {"other"}):
                    self.schema_errors.append({"field": item["field"], "type": item["type"]})


def evaluate(cases, interpreter, progress=None):
    logger = logging.getLogger("haksapick.trace")
    handler = UsageCapture()
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    rows = []
    try:
        for i, case in enumerate(cases, 1):
            handler.events.clear()
            handler.diagnostics.clear()
            handler.schema_errors.clear()
            handler.adjustments.clear()
            if progress:
                progress(i, len(cases), case["case_id"])
            started = time.monotonic()
            try:
                req = build_request(case)
                result = apply_policy(req, interpreter.interpret(req), datetime.fromisoformat(case["now"]))
                row = score(result, case)
            except (RecommendationError, NoticeAnalysisError, ValueError, TypeError):
                # Never serialize raw exceptions or provider payloads.
                row = {"error": "recommendation_failed", "strict_match": False,
                       "condition_hits": 0, "critical_candidates": [], "expected": case["expected"]}
            row.update(case_id=case["case_id"], duration_ms=round((time.monotonic()-started)*1000),
                       usage=handler.events[0] if len(handler.events) == 1 else None,
                       diagnostics=list(handler.diagnostics), schema_errors=handler.schema_errors[:20],
                       adjustments=list(handler.adjustments))
            rows.append(row)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
    return rows


def summarize(rows):
    n = len(rows)
    if not n:
        raise ValueError("empty_evaluation")
    relevant = sum(r["expected"]["relevance"] == "relevant" for r in rows)
    predicted = sum(r.get("actual", {}).get("relevance") == "relevant" for r in rows)
    hits = sum(r["expected"]["relevance"] == "relevant" and r.get("actual", {}).get("relevance") == "relevant" for r in rows)
    recommended = sum(r.get("actual", {}).get("bucket") == "recommend" for r in rows)
    expected_rec = sum(r["expected"]["bucket"] == "recommend" for r in rows)
    correct_rec = sum(r["expected"]["bucket"] == "recommend" and r.get("actual", {}).get("bucket") == "recommend" for r in rows)
    durations = sorted(r["duration_ms"] for r in rows)
    condition_total = sum(len(r["expected"]["matches"]) for r in rows)
    def usage_sum(key):
        vals = [r["usage"][key] for r in rows if r.get("usage") and type(r["usage"].get(key)) is int]
        return {"sum": sum(vals), "known_cases": len(vals)}
    return {"cases": n, "strict_matches": sum(r["strict_match"] for r in rows),
            "field_accuracy": {k: sum(r.get("fields", {}).get(k, False) for r in rows)/n for k in FIELDS},
            "condition_accuracy": sum(r["condition_hits"] for r in rows)/condition_total if condition_total else None,
            "relevance_recall": hits/relevant if relevant else None,
            "relevance_precision": hits/predicted if predicted else None,
            "recommend_recall": correct_rec/expected_rec if expected_rec else None,
            "recommend_precision": correct_rec/recommended if recommended else None,
            "errors": sum("error" in r for r in rows),
            "critical_candidates": sum(bool(r["critical_candidates"]) for r in rows),
            "semantic_review_pending": sum("result" in r for r in rows),
            "p50_ms": durations[math.ceil(n*.5)-1], "p95_ms": durations[math.ceil(n*.95)-1],
            "input_tokens": usage_sum("input_tokens"), "output_tokens": usage_sum("output_tokens"),
            "estimated_micro_usd": usage_sum("estimated_micro_usd")}


def authorize(args, digest, count):
    if args.engine == "baseline":
        return None
    if (not args.allow_paid or not args.confirm_reviewed or args.review_sha != digest
            or not args.reviewer.strip() or args.max_calls is None or args.budget_usd is None
            or os.getenv("CI", "").lower() in {"1", "true", "yes"}
            or os.getenv("GITHUB_ACTIONS", "").lower() == "true"
            or not os.getenv("ANTHROPIC_API_KEY")):
        raise ValueError("paid_run_requires_local_key_review_and_explicit_limits")
    if (not args.budget_usd.is_finite() or args.max_calls < count
            or args.budget_usd * 1_000_000 < reservation_for(MAX_RECOMMENDATION_OUTPUT_TOKENS)):
        raise ValueError("insufficient_or_invalid_limits")
    return LocalBudget(args.max_calls, int(args.budget_usd * 1_000_000))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["list", "run"])
    parser.add_argument("--engine", choices=["baseline", "claude", "sdk"], default="baseline")
    parser.add_argument("--split", choices=["development", "holdout"], default="development")
    parser.add_argument("--review-sha", default="")
    parser.add_argument("--reviewer", default="")
    parser.add_argument("--confirm-reviewed", action="store_true")
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--budget-usd", type=Decimal)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    digest, cases = load_cases()
    selected = [c for c in cases if c["split"] == args.split]
    if args.command == "list":
        print(json.dumps({"dataset_sha256": digest, "cases": selected}, ensure_ascii=False, indent=2))
        return 0
    try:
        if not args.out or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.out):
            raise ValueError("invalid_output_name")
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / (args.out + ".json")
        if path.exists():
            raise ValueError("output_already_exists")
        budget = authorize(args, digest, len(selected))
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))
    if budget is None:
        interpreter = LexicalRecommendationInterpreter()
    else:
        cls = LangChainClaudeRecommendationInterpreter if args.engine == "claude" else DirectClaudeRecommendationInterpreter
        interpreter = cls(budget=budget)
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                         stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    rows = evaluate(selected, interpreter, progress=lambda i, n, cid:
                    print(f"[recommendation evaluation] {i}/{n} {cid}", file=sys.stderr, flush=True))
    summary = summarize(rows)
    report = {"dataset_sha256": digest, "split": args.split, "engine": args.engine,
              "common_analysis_mode": "fixed_synthetic_fixture",
              "model": PINNED_MODEL if budget else None, "prompt_sha256": PROMPT_SHA256 if budget else None,
              "code_commit": commit, "gold_status": "reviewer_confirmed" if budget else "draft",
              "reviewer": args.reviewer if budget else None,
              "quality_status": "pending_human_semantic_review", "budget": budget.snapshot() if budget else None,
              "summary": summary, "rows": rows}
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"out": str(path), "summary": summary, "budget": report["budget"]}, ensure_ascii=False, indent=2))
    return 2 if budget and (summary["errors"] or summary["critical_candidates"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
