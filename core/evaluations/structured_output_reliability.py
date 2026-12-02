"""Small paid comparison using synthetic inputs and the existing daily ledger only.

No real user data, database access, raw model responses or credentials in the report.
Run before and after a transport change with the same fixtures.
"""
import argparse
from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from app.llm.adapter import LangChainClaudeInterpreter
from app.llm.budget import DailyBudget, PINNED_MODEL
from app.notice.analysis import analyze_notice
from app.notice.claude import LangChainClaudeNoticeInterpreter
from app.notice.recommendation_claude import LangChainClaudeRecommendationInterpreter
from app.schemas.dialogue import DialogueRequest
from app.schemas.notice import NoticeInput
from app.security import serialize_context
from app.telemetry import configure_local_logging
from test_recommendation_policy import inputs


def cases():
    searches = [
        ("search_initial", "AI 인턴 공지를 찾아줘.", [], "search"),
        ("search_existing", "AI나 인공지능 분야 인턴십 올라온 거 있어?", ["1", "2"], "search"),
        ("refine_eligibility", "방금 나온 공지 중에서 내 학년으로 지원할 수 있는 것만 확인해줄래?", ["1", "2"], "refine"),
        ("search_scholarship", "최근에 게시된 장학금 안내 좀 찾아줄 수 있어?", [], "search"),
        ("preference_future", "앞으로 교내 봉사나 재능기부 모집 소식도 받아보고 싶어요.", [], None),
    ]
    for key, message, ids, mode in searches:
        request = DialogueRequest(message=message, preference_version=0,
            notice_search_enabled=True, recent_notice_ids=ids, today_kst="2026-12-01",
            academic_profile={"year": 4, "enrollment_status": "enrolled"})
        def check(value, mode=mode):
            if mode is None:
                return value.decision == "propose" and bool(value.proposed_changes) and value.search_plan is None
            plan = value.search_plan
            return value.decision == "no_change" and plan is not None and plan.mode == mode and (
                mode != "refine" or plan.eligibility_check)
        yield "chat", key, request, check
    yield "notice", "notice_application", NoticeInput(notice_id="synthetic-application",
        title="재학생 봉사활동 모집", content="지원 대상: 3학년 이상 재학생\n신청 마감: 2028년 4월 9일\n신청 방법: 방문 신청"), (
        lambda value: value.kind == "application" and value.deadline.kind == "specified"
            and value.deadline.date.isoformat() == "2028-04-09")
    yield "notice", "notice_information", NoticeInput(notice_id="synthetic-information",
        title="도서관 휴관 안내", content="도서관 시설 점검으로 2028년 4월 9일 하루 휴관합니다. 신청이나 제출할 사항은 없습니다."), (
        lambda value: value.kind == "informational" and value.deadline.kind == "not_applicable")
    for missing in (False, True):
        request = inputs()
        if missing:
            request = request.model_copy(update={"academic_profile": request.academic_profile.model_copy(update={"year": None})})
        yield "recommendation", "recommend_unknown" if missing else "recommend_eligible", request, (
            lambda value, missing=missing: value.relevance in {"high", "medium"}
                and value.eligibility == ("unknown" if missing else "met_stated_requirements"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["baseline", "strict", "context", "fresh"])
    args = parser.parse_args()
    if os.getenv("HAKSAPICK_PAID_ENABLED") != "1" or not os.getenv("HAKSAPICK_BUDGET_LEDGER_PATH"):
        raise SystemExit("Explicit paid mode and existing shared ledger required")
    budget = DailyBudget(lambda: datetime.now(timezone.utc)).current()
    report = {"phase": args.phase, "model": PINNED_MODEL, "scope": "synthetic provider comparison; no DB or UI",
              "budget_before": budget.snapshot(), "cases": []}
    adapters = {"chat": LangChainClaudeInterpreter(PINNED_MODEL, budget),
                "notice": LangChainClaudeNoticeInterpreter(budget=budget),
                "recommendation": LangChainClaudeRecommendationInterpreter(budget=budget)}
    selected = cases()
    if args.phase == "context":
        request = DialogueRequest(message="AI나 인공지능 분야 인턴십 올라온 거 있어?",
            preference_version=1, notice_search_enabled=True, recent_notice_ids=["1", "2"],
            today_kst="2026-12-01", academic_profile={"year":4,"enrollment_status":"enrolled"},
            confirmed_preferences={"conditions":[{"condition_id":"i","polarity":"include","text":"AI 인턴 모집"}]},
            recent_history=[{"role":"user","content":"AI 인턴 공지를 찾아줘."},
                {"role":"assistant","content":"공지를 찾았어요."},
                {"role":"user","content":"그중 학부생이 지원할 수 있는 공지는?"},
                {"role":"assistant","content":"지원 자격을 확인할 후보가 있어요."},
                {"role":"user","content":"AI나 인공지능 분야 인턴십 올라온 거 있어?"},
                {"role":"assistant","content":"이미 관심 조건에 저장돼 있어요."}])
        selected = [("chat", "lookup_saved_interest_context", request,
            lambda value: value.decision == "no_change" and value.search_plan is not None
                and value.search_plan.mode == "search")]
    if args.phase == "fresh":
        request = DialogueRequest(message="방금 나온 공지 중에서 내 학년으로 지원할 수 있는 것만 확인해줄래?",
            preference_version=1, notice_search_enabled=True, recent_notice_ids=["2027", "1829"],
            today_kst="2026-12-01", academic_profile={"department":"컴퓨터인공지능학부", "year":4,"enrollment_status":"enrolled"},
            recent_history=[{"role":"user","content":"AI나 인공지능 분야 인턴십 올라온 거 있어?"},
                {"role":"assistant","content":"수집한 공지에서 검색어와 일치하는 소식을 찾았어요. 신청할 수 있는지와 마감일은 원문에서 확인해 주세요.\n[공지 ID 2027] [AI거점대학사업단] 해외 인턴십 홍보\n[공지 ID 1829] AI거점대학사업설립추진단 인텔(말레이시아) R&D 인턴십 참가학생 모집 안내"}])
        selected = [("chat", "eligibility_fresh_search_context", request,
            lambda value: value.decision == "no_change" and value.search_plan is not None
                and value.search_plan.mode == "refine" and value.search_plan.eligibility_check
                and not value.search_plan.groups and value.search_plan.posted_from is None
                and value.search_plan.posted_to is None and value.search_plan.site_name is None)]
    for kind, key, request, check in selected:
        started = time.monotonic()
        entry = {"case": key, "stage": kind, "contract_valid": False, "intent_match": False}
        try:
            # Adapter telemetry is safe, but the comparison report needs only aggregates.
            telemetry = io.StringIO()
            with redirect_stdout(telemetry):
                if args.phase == "fresh":
                    configure_local_logging()
                    result = adapters[kind]._interpret_once(request, serialize_context(request))
                else:
                    result = (analyze_notice(request, adapters[kind]).interpretation if kind == "notice"
                              else adapters[kind].interpret(request))
            entry.update(contract_valid=True, intent_match=bool(check(result)))
            if kind == "chat":
                entry["observed"] = {"decision": result.decision, "topic": result.topic,
                    "search_mode": result.search_plan.mode if result.search_plan else None,
                    "operations": len(result.proposed_changes)}
                if args.phase == "fresh" and result.search_plan:
                    entry["observed"].update(group_count=len(result.search_plan.groups),
                        has_posted_filter=bool(result.search_plan.posted_from or result.search_plan.posted_to),
                        has_site_filter=result.search_plan.site_name is not None,
                        eligibility_check=result.search_plan.eligibility_check)
        except Exception as error:
            category = type(error).__name__
            entry["error"] = category if category in {"InvalidStructuredOutput", "NoticeAnalysisError", "RecommendationError", "BudgetExceeded", "ValueError"} else "provider_or_other_error"
            if args.phase == "fresh":
                for line in telemetry.getvalue().splitlines():
                    if line.startswith('[Core] '):
                        event = json.loads(line[7:])
                        if event.get('stage') == 'provider_parse' and event.get('status') == 'error':
                            entry.setdefault('schema_issues', []).extend(event.get('schema_errors', []))
                            entry.setdefault('failure_categories', []).append({k:event[k] for k in
                                ('reason','parser_error_type','tool_call_count','stop_reason') if k in event})
        entry["duration_ms"] = round((time.monotonic() - started) * 1000)
        report["cases"].append(entry)
        print(json.dumps(entry), flush=True)
    report["budget_after"] = budget.snapshot()
    report["contract_passed"] = sum(c["contract_valid"] for c in report["cases"])
    report["intent_passed"] = sum(c["intent_match"] for c in report["cases"])
    output = Path(__file__).resolve().parents[2] / ".runtime" / f"schema-{args.phase}.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"phase": args.phase, "total": len(report["cases"]), "contract_passed": report["contract_passed"], "intent_passed": report["intent_passed"]}), flush=True)


if __name__ == "__main__":
    main()
