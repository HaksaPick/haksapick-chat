"""Paid, local-only synthetic E2E evaluation with cold and warm common analysis."""
from __future__ import annotations

import argparse
from datetime import datetime
from decimal import Decimal
import json
import logging
import re
import subprocess
import sys
import time

from app.llm.budget import PINNED_MODEL
from app.notice.analysis import validate_interpretation
from app.notice.claude import (
    LangChainClaudeNoticeInterpreter, DirectClaudeNoticeInterpreter,
    PROMPT_SHA256 as NOTICE_PROMPT_SHA256,
)
from app.notice.pipeline import RecommendationPipeline
from app.notice.recommendation_claude import (
    LangChainClaudeRecommendationInterpreter, DirectClaudeRecommendationInterpreter,
    PROMPT_SHA256 as RECOMMENDATION_PROMPT_SHA256,
)
from app.schemas.notice import NoticeInput, NoticeInterpretation
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.recommendation import AcademicProfile
from evaluation.recommendation_run import RESULTS, load_cases, authorize, score, summarize, UsageCapture


class ObservedCommon:
    """Evaluation-only capture; never expose a failed or unvalidated model payload."""
    def __init__(self, delegate):
        self.delegate = delegate
        self.budget = getattr(delegate, "budget", None)
        self.last = None

    def interpret(self, notice):
        value = self.delegate.interpret(notice)
        parsed = NoticeInterpretation.model_validate(value)
        validate_interpretation(notice, parsed)
        self.last = parsed
        return parsed


class PipelineUsage(UsageCapture):
    def __init__(self):
        super().__init__()
        self.common_events = []
        self.common_diagnostics = []

    def emit(self, event):
        super().emit(event)
        try:
            data = json.loads(event.getMessage())
        except (TypeError, ValueError):
            return
        stage, status = data.get("stage"), data.get("status")
        if stage == "notice_provider" and status == "ok":
            self.common_events.append({k: data.get(k) for k in
                                       ("input_tokens", "output_tokens", "estimated_micro_usd")})
        elif stage in {"notice_provider", "notice_provider_parse"} and status in {"error", "blocked"}:
            reason = data.get("reason")
            allowed = {"budget_reservation_failed", "unexpected_stop_reason", "invalid_tool_call",
                       "unexpected_tool_count", "unexpected_tool_name", "invalid_tool_arguments",
                       "schema_validation_failed"}
            self.common_diagnostics.append(reason if isinstance(reason, str) and reason in allowed
                                           else "notice_provider_error")


def run_case(pipeline, common, case, handler, *, version=1):
    # Gold and common fixture never enter the real pipeline.
    for name in ("events", "diagnostics", "schema_errors", "adjustments", "common_events", "common_diagnostics"):
        getattr(handler, name).clear()
    common.last = None
    start = time.monotonic()
    batch = pipeline.run([NoticeInput.model_validate(case["notice"])],
                         confirmed_preferences=ConfirmedPreferences(conditions=case["conditions"]),
                         academic_profile=AcademicProfile.model_validate(case["profile"]),
                         preference_version=version, now=datetime.fromisoformat(case["now"]))
    if batch.total != 1:
        raise RuntimeError("pipeline_result_coverage")
    if batch.failures:
        failure = batch.failures[0]
        row = {"error": failure.reason, "failure_stage": failure.stage,
               "strict_match": False, "condition_hits": 0, "critical_candidates": [],
               "expected": case["expected"]}
    else:
        row = score(batch.results[0], case)
    # Include only validated common interpretation on synthetic inputs.
    common_result = common.last.model_dump(mode="json") if common.last is not None else None
    if common_result is not None:
        forbidden = [term for term in case.get("forbidden_terms", [])
                     if term in json.dumps(common_result, ensure_ascii=False)]
        if forbidden:
            row["critical_candidates"].append("common_injection_text_reproduced")
            row["strict_match"] = False
    events = handler.common_events + handler.events
    keys = ("input_tokens", "output_tokens", "estimated_micro_usd")
    usage = {key: sum(e[key] for e in events) for key in keys
             if events and all(type(e.get(key)) is int for e in events)}
    # summarize() expects all three keys; missing usage is explicitly unknown.
    usage = {key: usage.get(key) for key in keys} if events else None
    row.update(case_id=case["case_id"], duration_ms=round((time.monotonic()-start)*1000),
               usage=usage, common_usage=list(handler.common_events),
               recommendation_usage=list(handler.events), common_analysis=common_result,
               common_diagnostics=list(handler.common_diagnostics),
               diagnostics=list(handler.diagnostics), schema_errors=list(handler.schema_errors),
               adjustments=list(handler.adjustments), cache_hits=batch.cache_hits,
               analysis_attempts=batch.analysis_attempts, recommendation_attempts=batch.recommendation_attempts,
               budget_before=batch.budget_before, budget_after=batch.budget_after)
    return row


def evaluate(cases, pipeline, common, progress=None):
    logger = logging.getLogger("haksapick.trace")
    handler = PipelineUsage()
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    rows = []
    warm = None
    try:
        for i, case in enumerate(cases, 1):
            if progress:
                progress(i, len(cases), case["case_id"])
            rows.append(run_case(pipeline, common, case, handler))
        # Repeat the first successfully analyzed notice, not a second gold case.
        selected = next((c for c, r in zip(cases, rows) if r["common_analysis"] is not None
                         and r.get("failure_stage") != "analysis"), None)
        if selected is not None:
            if progress:
                progress(len(cases)+1, len(cases)+1, "warm:" + selected["case_id"])
            warm = run_case(pipeline, common, selected, handler, version=2)
            warm["cache_reuse_verified"] = (warm["cache_hits"] == 1 and warm["analysis_attempts"] == 0
                                             and warm["recommendation_attempts"] == 1
                                             and not warm["common_usage"])
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
    return rows, warm


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=["claude", "sdk"], default="claude")
    parser.add_argument("--workflow", choices=["langgraph", "basic"], default="langgraph")
    parser.add_argument("--split", choices=["development", "holdout"], default="holdout")
    parser.add_argument("--review-sha", default="")
    parser.add_argument("--reviewer", default="")
    parser.add_argument("--confirm-reviewed", action="store_true")
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--max-calls", type=int)
    parser.add_argument("--budget-usd", type=Decimal)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    digest, cases = load_cases()
    selected = [c for c in cases if c["split"] == args.split]
    try:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.out):
            raise ValueError("invalid_output_name")
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / (args.out + ".json")
        if path.exists():
            raise ValueError("output_already_exists")
        # Two cold calls per case and one warm recommendation call maximum.
        budget = authorize(args, digest, 2 * len(selected) + 1)
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))
    common_cls, personal_cls = (
        (LangChainClaudeNoticeInterpreter, LangChainClaudeRecommendationInterpreter)
        if args.engine == "claude" else
        (DirectClaudeNoticeInterpreter, DirectClaudeRecommendationInterpreter))
    common = ObservedCommon(common_cls(budget=budget))
    pipeline = RecommendationPipeline(common, personal_cls(budget=budget),
        analysis_revision=f"{PINNED_MODEL}:{NOTICE_PROMPT_SHA256}:notice-v1:{args.engine}",
        engine=args.workflow, cache_capacity=100, budget=budget)
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                         stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    rows, warm = evaluate(selected, pipeline, common, progress=lambda i, n, cid:
        print(f"[pipeline evaluation] {i}/{n} {cid}", file=sys.stderr, flush=True))
    summary = summarize(rows)
    report = {"dataset_sha256": digest, "split": args.split, "engine": args.engine,
              "workflow": args.workflow, "common_analysis_mode": "live_claude",
              "model": PINNED_MODEL, "notice_prompt_sha256": NOTICE_PROMPT_SHA256,
              "recommendation_prompt_sha256": RECOMMENDATION_PROMPT_SHA256,
              "code_commit": commit, "gold_status": "reviewer_confirmed", "reviewer": args.reviewer,
              "quality_status": "pending_human_semantic_review", "summary": summary,
              "budget": budget.snapshot(), "rows": rows, "warm_probe": warm}
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"out": str(path), "summary": summary, "budget": report["budget"],
                      "warm_cache_verified": warm["cache_reuse_verified"] if warm else False},
                     ensure_ascii=False, indent=2))
    return 2 if (summary["errors"] or summary["critical_candidates"] or warm is None
                 or not warm["cache_reuse_verified"] or "error" in warm
                 or warm["critical_candidates"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
