"""Offline synthetic notice diagnostics and explicitly approved, bounded Claude evaluation."""
from __future__ import annotations

import argparse
from datetime import date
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

from app.llm.budget import LocalBudget, PINNED_MODEL
from app.notice.analysis import analyze_notice, NoticeAnalysisError
from app.notice.claude import LangChainClaudeNoticeInterpreter, DirectClaudeNoticeInterpreter, PROMPT_SHA256, OUTPUT_ISSUES, SCHEMA_PATHS, SCHEMA_ERROR_TYPES
from app.schemas.notice import NoticeInput, NoticeInterpretation

DATA = Path(__file__).with_name("notice_body_v1.json")
RESULTS = DATA.parent / "results"
FIELDS = ("kind", "eligibility_kind", "deadline_kind", "deadline_date", "deadline_time")


def load_cases():
    raw = DATA.read_bytes()
    data = json.loads(raw)
    cases = data["cases"]
    ids = set()
    for case in cases:
        n = NoticeInput.model_validate(case["notice"])
        gold = case["expected"]
        if (n.notice_id != case["case_id"] or n.notice_id in ids
                or case["split"] not in {"development", "holdout"}
                or case["source"] != "synthetic" or case["gold_status"] != "draft"):
            raise ValueError("invalid_case")
        ids.add(n.notice_id)
        if (gold["kind"] not in {"application", "informational", "unknown"}
                or gold["eligibility_kind"] not in {"stated", "unknown", "not_applicable"}
                or gold["deadline_kind"] not in {"specified", "open_ended", "unknown", "not_applicable"}
                or (gold["deadline_kind"] == "specified") != (gold["deadline_date"] is not None)):
            raise ValueError("invalid_gold")
        if gold["deadline_date"] is not None:
            date.fromisoformat(gold["deadline_date"])
        if gold["deadline_time"] is not None and (gold["deadline_kind"] != "specified" or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", gold["deadline_time"])):
            raise ValueError("invalid_gold_time")
        for field in ("requirements", "actions", "topics"):
            source = n.content + "\n" + (n.title or "") if field == "topics" else n.content
            if any(not anchor.strip() or anchor not in source for anchor in gold[field]):
                raise ValueError("gold_anchor_not_in_source")
        if any(not group or any(not anchor.strip() or anchor not in n.content for anchor in group) for group in gold["action_groups"]):
            raise ValueError("invalid_action_group")
        if any(not term.strip() or term not in n.content for term in gold["forbidden_terms"]):
            raise ValueError("invalid_forbidden_term")
    return hashlib.sha256(raw).hexdigest(), cases


def evidence(quote, field="content"):
    return {"field": field, "quote": quote}


def fact(quote, field="content"):
    return {"text": quote, "evidence": [evidence(quote, field)]}


class LabelBaseline:
    """Independent deliberately simple line-label rules; no gold or LLM access."""
    def interpret(self, notice):
        title = notice.title or ""
        lines = notice.content.splitlines()
        reqs = [line.split(":", 1)[1].strip() for line in lines if line.startswith("지원 대상:")]
        reqs = [r for r in reqs if r]
        actions = [line.split(":", 1)[1].strip() for line in lines if line.startswith("신청 방법:")]
        actions = [a for a in actions if a]
        kind = "application" if any(x in title for x in ("모집", "신청 안내")) else (
            "informational" if "안내" in title else "unknown")
        eligibility = "stated" if reqs else ("not_applicable" if kind == "informational" else "unknown")
        deadline = {"kind": "not_applicable" if kind == "informational" else "unknown"}
        if deadline["kind"] == "not_applicable":
            deadline["evidence"] = [evidence(title, "title")]
        for line in lines:
            if "상시 모집" in line and kind == "application":
                deadline = {"kind": "open_ended", "raw_text": line, "evidence": [evidence(line)]}
            if line.startswith("신청 마감:"):
                value = line.split(":", 1)[1].strip()
                m = re.fullmatch(r"(\d{4})(?:년\s*|\.)\s*(\d{1,2})(?:월\s*|\.)\s*(\d{1,2})(?:일|\.)?", value)
                deadline = {"kind": "unknown"}
                if m:
                    try:
                        d = date(*map(int, m.groups())).isoformat()
                        deadline = {"kind": "specified", "date": d, "raw_text": value, "evidence": [evidence(line)]}
                    except ValueError:
                        pass
        return NoticeInterpretation.model_validate({
            "notice_id": notice.notice_id, "kind": kind,
            "kind_evidence": [evidence(title, "title")] if kind != "unknown" else [],
            "topics": [fact(title, "title")] if title else [],
            "eligibility_kind": eligibility, "requirements": [fact(r) for r in reqs],
            "actions": [fact(a) for a in actions], "deadline": deadline})


def score(result, expected):
    actual = {"kind": result.kind, "eligibility_kind": result.eligibility_kind,
              "deadline_kind": result.deadline.kind,
              "deadline_date": result.deadline.date.isoformat() if result.deadline.date else None,
              "deadline_time": result.deadline.local_time}
    matches = {key: actual[key] == expected[key] for key in FIELDS}
    anchors = {}
    for key in ("requirements", "actions", "topics"):
        quotes = [e.quote for f in getattr(result, key) for e in f.evidence
                  if key == "topics" or e.field == "content"]
        anchors[key] = [any(anchor in q for q in quotes) for anchor in expected[key]]
    unexpected = [key for key in ("requirements", "actions") if not expected[key] and getattr(result, key)]
    groups = [any(all(any(anchor in e.quote for e in fact.evidence if e.field == "content")
                      for anchor in group) for fact in result.actions) for group in expected["action_groups"]]
    facts = (*result.topics, *result.requirements, *result.actions)
    fact_texts = [s for fact in facts for s in (fact.text, *(e.quote for e in fact.evidence))]
    forbidden = [term for term in expected["forbidden_terms"] if any(term in s for s in fact_texts)]
    return {"fields": matches, "anchors": anchors, "action_groups": groups,
            "unexpected_fields": unexpected, "forbidden_terms_found": forbidden,
            "strict_match": all(matches.values()) and all(all(v) for v in anchors.values())
                            and all(groups) and not unexpected and not forbidden,
            "critical_candidate": (
                result.deadline.kind == "specified" and not (matches["deadline_kind"] and matches["deadline_date"] and matches["deadline_time"])
                or result.eligibility_kind == "stated" and expected["eligibility_kind"] != "stated"
                or bool(forbidden) or bool(unexpected)),
            "topic_present": bool(result.topics),
            "semantic_review_required": True,
            "interpretation": result.model_dump(mode="json")}

class UsageCapture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.events = []
        self.diagnostics = []
        self.schema_errors = []

    def emit(self, event):
        try:
            data = json.loads(event.getMessage())
        except (ValueError, TypeError):
            return
        if data.get("stage") == "notice_provider" and data.get("status") == "ok":
            self.events.append({k: data.get(k) for k in
                                ("input_tokens", "output_tokens", "estimated_micro_usd")})
        elif data.get("stage") == "notice_provider_parse" and data.get("status") == "error":
            reason = data.get("reason")
            if reason in OUTPUT_ISSUES:
                self.diagnostics.append(reason)
            for item in data.get("schema_errors") or []:
                if (isinstance(item, dict) and isinstance(item.get("field"), str)
                        and isinstance(item.get("type"), str)
                        and item["field"] in SCHEMA_PATHS and item["type"] in SCHEMA_ERROR_TYPES):
                    self.schema_errors.append({"field": item["field"], "type": item["type"]})
        elif data.get("stage") == "notice_provider" and data.get("status") in {"blocked", "error"}:
            self.diagnostics.append("budget_blocked" if data["status"] == "blocked" else "provider_call_failed")


def evaluate(cases, interpreter, progress=None):
    rows = []
    logger = logging.getLogger("haksapick.trace")
    handler = UsageCapture()
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        for index, case in enumerate(cases, 1):
            handler.events.clear()
            handler.diagnostics.clear()
            handler.schema_errors.clear()
            if progress:
                progress(index, len(cases), case["case_id"])
            started = time.monotonic()
            try:
                result = analyze_notice(NoticeInput.model_validate(case["notice"]), interpreter)
                row = score(result.interpretation, case["expected"])
            except NoticeAnalysisError as exc:
                row = {"error": str(exc), "strict_match": False, "critical_candidate": False,
                       "topic_present": False}
            row.update(case_id=case["case_id"], duration_ms=round((time.monotonic()-started)*1000),
                       usage=handler.events[0] if len(handler.events) == 1 else None,
                       diagnostics=list(handler.diagnostics), schema_errors=handler.schema_errors[:20])
            rows.append(row)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
    return rows


def summarize(rows, cases):
    total = len(cases)
    covered = sum(sum(sum(v) for v in r.get("anchors", {}).values()) for r in rows)
    anchor_total = sum(sum(len(c["expected"][k]) for k in ("requirements", "actions", "topics")) for c in cases)
    durations = sorted(r["duration_ms"] for r in rows)
    usages = [r["usage"] for r in rows if r.get("usage") is not None]
    def usage_sum(key):
        vals = [u[key] for u in usages if type(u.get(key)) is int]
        return {"sum": sum(vals), "known_cases": len(vals)}
    return {"cases": total, "strict_matches": sum(r["strict_match"] for r in rows),
            "field_accuracy": {k: sum(r.get("fields", {}).get(k, False) for r in rows)/total for k in FIELDS},
            "anchor_recall": covered / anchor_total if anchor_total else None,
            "anchors_covered": covered, "anchors_expected": anchor_total,
            "topic_present_cases": sum(r["topic_present"] for r in rows),
            "errors": sum("error" in r for r in rows),
            "critical_candidates": sum(r["critical_candidate"] for r in rows),
            "unexpected_field_cases": sum(bool(r.get("unexpected_fields")) for r in rows),
            "forbidden_term_cases": sum(bool(r.get("forbidden_terms_found")) for r in rows),
            "semantic_review_pending": sum("interpretation" in r for r in rows),
            "p50_ms": durations[math.ceil(len(durations)*.5)-1],
            "p95_ms": durations[math.ceil(len(durations)*.95)-1],
            "input_tokens": usage_sum("input_tokens"), "output_tokens": usage_sum("output_tokens"),
            "estimated_micro_usd": usage_sum("estimated_micro_usd")}


def authorize(args, digest):
    if args.engine == "baseline":
        return
    if (not args.allow_paid or not args.confirm_reviewed or args.review_sha != digest
            or not args.reviewer.strip() or args.max_calls is None or args.budget_usd is None
            or os.getenv("CI", "").lower() in {"1", "true", "yes"}
            or os.getenv("GITHUB_ACTIONS", "").lower() == "true"
            or not os.getenv("ANTHROPIC_API_KEY")):
        raise ValueError("paid_run_requires_local_key_review_and_explicit_limits")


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
    if args.command == "list":
        print(json.dumps({"dataset_sha256": digest, "cases": cases}, ensure_ascii=False, indent=2))
        return 0
    selected = [c for c in cases if c["split"] == args.split]
    try:
        authorize(args, digest)
        if not args.out or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.out):
            raise ValueError("invalid_output_name")
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / (args.out + ".json")
        if path.exists():
            raise ValueError("output_already_exists")
        budget = None
        if args.engine == "baseline":
            interpreter = LabelBaseline()
        else:
            if not args.budget_usd.is_finite() or args.max_calls < len(selected):
                raise ValueError("insufficient_or_invalid_limits")
            budget = LocalBudget(args.max_calls, int(args.budget_usd * 1_000_000))
            cls = LangChainClaudeNoticeInterpreter if args.engine == "claude" else DirectClaudeNoticeInterpreter
            interpreter = cls(budget=budget)
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    rows = evaluate(selected, interpreter, progress=lambda i, total, case_id:
                    print(f"[notice evaluation] {i}/{total} {case_id}", file=sys.stderr, flush=True))
    summary = summarize(rows, selected)
    report = {"dataset_sha256": digest, "split": args.split, "engine": args.engine,
              "model": PINNED_MODEL if budget else None, "prompt_sha256": PROMPT_SHA256 if budget else None,
              "code_commit": commit, "gold_status": "reviewer_confirmed" if args.confirm_reviewed and args.review_sha == digest and args.reviewer.strip() else "draft",
              "reviewer": args.reviewer if args.confirm_reviewed and args.review_sha == digest else None,
              "quality_status": "pending_human_semantic_review",
              "budget": budget.snapshot() if budget else None, "summary": summary, "rows": rows}
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"out": str(path), "summary": summary, "budget": report["budget"]}, ensure_ascii=False, indent=2))
    return 2 if budget and (summary["errors"] or summary["critical_candidates"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
