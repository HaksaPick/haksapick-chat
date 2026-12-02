from unittest.mock import Mock
import json

import pytest

from app.llm.budget import LocalBudget
from app.notice.analysis import analyze_notice, NoticeAnalysisError
from app.notice.claude import LangChainClaudeNoticeInterpreter, DirectClaudeNoticeInterpreter
from app.notice.notice_evidence import evidence_catalog, NoticeProviderInterpretation
from app.schemas.notice import NoticeInput, NoticeInterpretation


def notice():
    return NoticeInput(notice_id="n", title="봉사활동 모집",
                       content="지원 대상:  재학생\n신청 마감: 2026년 12월 8일\n신청 방법: 방문 신청",
                       source_url="https://example.edu/notice")


def payload():
    return {"notice_id": "n", "kind": "application", "kind_evidence": [1],
            "topics": [{"text": "봉사활동", "evidence": [1]}],
            "eligibility_kind": "stated",
            "requirements": [{"text": "재학생", "evidence": [2]}],
            "actions": [{"text": "방문 신청", "evidence": [4]}],
            "deadline": {"kind": "specified", "date": "2026-12-08",
                         "raw_text": "2026년 12월 8일", "local_time": None, "evidence": [3]}}


@pytest.mark.parametrize("adapter", [LangChainClaudeNoticeInterpreter, DirectClaudeNoticeInterpreter])
@pytest.mark.parametrize("singleton", [False, True])
def test_provider_ids_resolve_to_exact_source_and_keep_domain(adapter, singleton):
    n = notice()
    raw = payload()
    if singleton:
        raw["kind_evidence"] = 1
        raw["requirements"][0]["evidence"] = 2
    else:
        NoticeProviderInterpretation.model_validate(raw)
    obj = adapter(budget=LocalBudget(1, 1_000_000))
    obj._invoke = Mock(return_value=(raw, 100, 100, None))
    a = analyze_notice(n, obj)
    assert isinstance(a.interpretation, NoticeInterpretation)
    assert a.interpretation.kind_evidence[0].quote == n.title
    assert a.interpretation.requirements[0].evidence[0].quote == "지원 대상:  재학생"
    assert a.interpretation.deadline.evidence[0].quote == "신청 마감: 2026년 12월 8일"
    assert a.interpretation.deadline.date.isoformat() == "2026-12-08"
    ctx = json.loads(obj._invoke.call_args.args[0])
    assert set(ctx) == {"notice_id", "evidence_catalog"}
    assert ctx["evidence_catalog"] == evidence_catalog(n)
    assert obj._invoke.call_count == 1


@pytest.mark.parametrize("invalid", [[999], [True], ["1"], [1, 1], None, "1"])
def test_bad_evidence_reference_fails_closed(invalid):
    raw = payload()
    raw["kind_evidence"] = invalid
    obj = LangChainClaudeNoticeInterpreter(budget=LocalBudget(1, 1_000_000))
    obj._invoke = Mock(return_value=(raw, 100, 100, None))
    with pytest.raises(NoticeAnalysisError, match="interpreter_failed"):
        analyze_notice(notice(), obj)
    assert obj._invoke.call_count == 1


def test_legacy_quote_still_has_exact_source_guard():
    raw = payload()
    raw["kind_evidence"] = [{"field": "title", "quote": "없는 근거"}]
    obj = LangChainClaudeNoticeInterpreter(budget=LocalBudget(1, 1_000_000))
    obj._invoke = Mock(return_value=(raw, 100, 100, None))
    with pytest.raises(NoticeAnalysisError, match="evidence_not_in_source"):
        analyze_notice(notice(), obj)


@pytest.mark.parametrize("kind", ["not_applicable", "open_ended"])
def test_ungrounded_known_deadline_retains_valid_facts_but_becomes_unknown(kind):
    raw = payload()
    raw["deadline"] = {"kind": kind, "date": None, "local_time": None,
                       "raw_text": None, "evidence": []}
    obj = LangChainClaudeNoticeInterpreter(budget=LocalBudget(1, 1_000_000))
    obj._invoke = Mock(return_value=(raw, 100, 100, None))
    analysis = analyze_notice(notice(), obj)
    assert analysis.interpretation.deadline.kind == "unknown"
    assert analysis.interpretation.deadline.date is None
    assert analysis.interpretation.requirements
    assert obj._invoke.call_count == 1


def test_catalog_covers_tail_of_long_or_fragmented_source():
    for body in ["가"*29000 + "신청 마감: 2026년 12월 8일",
                 "가\n"*12000 + "신청 마감: 2026년 12월 8일"]:
        n = notice().model_copy(update={"content": body})
        spans = evidence_catalog(n)
        assert len(spans) <= 512
        assert all(e["quote"] in (n.title if e["field"] == "title" else n.content) for e in spans)
        assert any("신청 마감: 2026년 12월 8일" in e["quote"] for e in spans)
