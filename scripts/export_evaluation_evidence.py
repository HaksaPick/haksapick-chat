"""Export reviewed numeric evaluation evidence, never raw rows or model text.

Run locally after checking the source is synthetic/public-excerpt evaluation only.
No network, no API calls, no modification to the original report.
"""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

METRICS = (
    "cases", "strict_matches", "strict_case_accuracy", "decision_accuracy",
    "decision_macro_f1", "anchor_recall", "anchors_covered", "anchors_expected",
    "condition_accuracy", "relevance_recall", "relevance_precision",
    "recommend_recall", "recommend_precision", "errors", "critical_candidates",
    "semantic_review_pending", "p50_ms", "p95_ms", "input_tokens",
    "output_tokens", "estimated_micro_usd", "rule_routed_cases",
    "interpreter_routed_cases", "usage_observed_cases", "unnecessary_questions",
)
RETRIEVAL_MODE = re.compile(
    r"(?:keyword|bm25_(?:word|char_bigram)|dictionary_(?:word|char_bigram)|"
    r"bm25_dictionary_(?:word|char_bigram)|tfidf_(?:word|char_bigram)|"
    r"claude_(?:word|char_bigram)|bm25_claude_(?:word|char_bigram))"
    r"_(?:positive_only|top3|top5|top10)|all_candidates"
)


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def numeric_fields(obj, keys):
    return {k: number(obj[k]) for k in keys if k in obj and number(obj[k]) is not None}


def project(report, digest):
    if not isinstance(report, dict):
        raise ValueError("invalid_report")
    out = {"schema_version": 1, "source_sha256": digest,
           "provenance": "reviewed numeric projection; original remains local"}
    for k in ("dataset_sha256", "prompt_sha256", "code_commit"):
        value = report.get(k)
        if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}" if k == "code_commit" else r"[0-9a-f]{64}", value):
            out[k] = value
    for k, allowed in {
        "split": ("development", "holdout"),
        "engine": ("baseline", "claude", "sdk"),
        "model": ("claude-haiku-4-5-20251001",),
        "gold_status": ("draft", "reviewer_confirmed"),
        "quality_status": ("pending_human_semantic_review", "pending_human_relevance_review",
                           "pending_human_relevance_and_alias_review"),
        "common_analysis_mode": ("fixed_synthetic_fixture",),
    }.items():
        if report.get(k) in allowed:
            out[k] = report[k]
    if type(report.get("draft_pilot_not_gold")) is bool:
        out["draft_pilot_not_gold"] = report["draft_pilot_not_gold"]
    summary = report.get("summary")
    if isinstance(summary, dict) and number(summary.get("cases")) is not None:
        values = numeric_fields(summary, METRICS)
        for k in ("input_tokens", "output_tokens", "estimated_micro_usd"):
            if isinstance(summary.get(k), dict):
                values[k] = numeric_fields(summary[k], ("sum", "known_cases"))
        for k in ("critical_cases", "wrong_proposal_cases", "semantic_review_cases"):
            if isinstance(summary.get(k), list):
                values[k + "_count"] = len(summary[k])
        if isinstance(summary.get("errors"), dict):
            values["errors"] = sum(number(x) or 0 for x in summary["errors"].values())
        if isinstance(summary.get("operations_micro"), dict):
            values["operations_micro"] = numeric_fields(summary["operations_micro"], ("precision", "recall", "f1", "tp", "fp", "fn"))
        out["summary"] = values
    elif isinstance(report.get("original"), dict) and isinstance(report["original"].get("summary"), dict):
        modes = {}
        for k, v in report["original"]["summary"].items():
            if RETRIEVAL_MODE.fullmatch(k) and isinstance(v, dict):
                modes[k] = numeric_fields(v, ("hits", "expected", "selected", "recall", "precision", "macro_ndcg",
                                             "no_match_cases", "no_match_correct_empty", "no_match_selected"))
        if not modes:
            raise ValueError("unsupported_retrieval_report")
        out["retrieval_summary"] = modes
        if type(report.get("comparison_complete")) is bool:
            out["comparison_complete"] = report["comparison_complete"]
    else:
        raise ValueError("unsupported_report_shape")
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--confirm-reviewed", action="store_true", required=True)
    args = p.parse_args()
    raw = args.source.read_bytes()
    out = project(json.loads(raw), hashlib.sha256(raw).hexdigest())
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(out, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")
    print("Exported reviewed numeric summary; original unchanged.")


if __name__ == "__main__":
    main()
