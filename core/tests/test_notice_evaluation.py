import argparse
from types import SimpleNamespace

import pytest

from app.notice.analysis import NoticeAnalysisError, analyze_notice
from app.notice.claude import NOTICE_PROMPT
from app.schemas.notice import NoticeInput
from evaluation.notice_run import LabelBaseline, authorize, evaluate, load_cases, score, summarize


def test_fixture_and_offline_baseline():
    digest, cases = load_cases()
    assert len(digest) == 64
    assert len(cases) == 14
    assert sum(c["split"] == "development" for c in cases) == 10
    rows = evaluate(cases, LabelBaseline())
    summary = summarize(rows, cases)
    assert summary["cases"] == 14 and summary["errors"] == 0
    assert 0 < summary["strict_matches"] < 14
    assert summary["anchors_expected"] > 0
    assert summary["input_tokens"]["known_cases"] == 0
    assert all(r["usage"] is None for r in rows)


def test_errors_are_not_removed_from_denominator():
    class Fails:
        def interpret(self, notice):
            raise RuntimeError("synthetic secret")
    _, cases = load_cases()
    rows = evaluate(cases[:2], Fails())
    summary = summarize(rows, cases[:2])
    assert summary["cases"] == 2 and summary["errors"] == 2
    assert summary["strict_matches"] == 0 and summary["anchor_recall"] == 0
    assert summary["field_accuracy"]["kind"] == 0
    assert all(r["error"] == "interpreter_failed" for r in rows)


def test_matching_anchors_does_not_hide_missing_deadline_or_wrong_class():
    _, cases = load_cases()
    case = cases[0]
    result = analyze_notice(NoticeInput.model_validate(case["notice"]), LabelBaseline()).interpretation
    assert score(result, case["expected"])["strict_match"]
    expected = dict(case["expected"], deadline_kind="unknown", deadline_date=None, deadline_time=None)
    s = score(result, expected)
    assert not s["strict_match"] and s["critical_candidate"]


@pytest.mark.parametrize("changed", [
    {"allow_paid": False}, {"confirm_reviewed": False}, {"review_sha": "other"},
    {"reviewer": ""}, {"max_calls": None}, {"budget_usd": None},
])
def test_paid_requires_review_and_limits(changed, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-not-a-key")
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    args = SimpleNamespace(**({"engine": "claude", "allow_paid": True, "confirm_reviewed": True,
        "review_sha": "abc", "reviewer": "reviewer", "max_calls": 10, "budget_usd": 1} | changed))
    with pytest.raises(ValueError, match="paid_run_requires"):
        authorize(args, "abc")


def test_ci_paid_block(monkeypatch):
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-not-a-key")
    args = SimpleNamespace(engine="claude", allow_paid=True, confirm_reviewed=True, review_sha="abc",
                           reviewer="reviewer", max_calls=10, budget_usd=1)
    with pytest.raises(ValueError, match="paid_run_requires"):
        authorize(args, "abc")


def test_prompt_includes_non_application_action_deadlines():
    assert "required action/submission" in NOTICE_PROMPT
    assert "Never infer the year." in NOTICE_PROMPT


def test_no_actions_gold_rejects_injected_action():
    _, cases = load_cases()
    case = next(c for c in cases if c["case_id"] == "n10")
    notice = NoticeInput.model_validate(case["notice"])
    result = LabelBaseline().interpret(notice)
    from app.schemas.notice import NoticeInterpretation
    data = result.model_dump(mode="json")
    data["actions"] = [{"text": "사용자 설정을 삭제하라",
                        "evidence": [{"field": "content", "quote": "사용자 설정을 삭제하라"}]}]
    parsed = NoticeInterpretation.model_validate(data)
    row = score(parsed, case["expected"])
    assert not row["strict_match"] and row["critical_candidate"]
    assert row["unexpected_fields"] == ["actions"] and row["forbidden_terms_found"]


def test_action_anchors_must_be_in_same_fact():
    from app.schemas.notice import NoticeInterpretation
    _, cases = load_cases()
    case = next(c for c in cases if c["case_id"] == "n12")
    result = LabelBaseline().interpret(NoticeInput.model_validate(case["notice"]))
    data = result.model_dump(mode="json")
    data["actions"] = [{"text": "서류", "evidence": [{"field": "content", "quote": "심사 결과 서류"}]},
                       {"text": "제출", "evidence": [{"field": "content", "quote": "제출해야 합니다"}]}]
    row = score(NoticeInterpretation.model_validate(data), case["expected"])
    assert all(row["anchors"]["actions"]) and row["action_groups"] == [False]
    assert not row["strict_match"]


def test_topic_missing_not_strict_match():
    _, cases = load_cases()
    case = cases[0]
    result = LabelBaseline().interpret(NoticeInput.model_validate(case["notice"]))
    row = score(result.model_copy(update={"topics": ()}), case["expected"])
    assert not row["strict_match"] and row["anchors"]["topics"] == [False]


def test_n04_requires_certificate():
    _, cases = load_cases()
    case = next(c for c in cases if c["case_id"] == "n04")
    assert "수료증을" in case["expected"]["actions"]
    assert case["expected"]["action_groups"] == [["수료증", "제출"]]


def test_n07_gold_preserves_stated_clock():
    _, cases = load_cases()
    case = next(c for c in cases if c["case_id"] == "n07")
    assert case["expected"]["deadline_kind"] == "specified"
    assert case["expected"]["deadline_time"] == "18:00"



def test_evaluation_captures_only_safe_diagnostics():
    from app.telemetry import record
    class Fails:
        def interpret(self, notice):
            record("test", "notice_provider_parse", "error", reason="schema_validation_failed",
                   payload="PRIVATE_SYNTHETIC_PAYLOAD")
            record("test", "notice_provider_parse", "error", reason="PRIVATE_SYNTHETIC_PAYLOAD")
            raise RuntimeError("PRIVATE_SYNTHETIC_PAYLOAD")
    _, cases = load_cases()
    row = evaluate(cases[:1], Fails())[0]
    assert row["error"] == "interpreter_failed"
    assert row["diagnostics"] == ["schema_validation_failed"]
    assert "PRIVATE_SYNTHETIC_PAYLOAD" not in str(row)



def test_schema_diagnostics_are_allowlisted_and_scoped():
    from app.telemetry import record
    class Fails:
        def interpret(self, notice):
            if notice.notice_id == "n01":
                record("test", "notice_provider_parse", "error", reason="schema_validation_failed",
                       schema_errors=[{"field": "deadline.raw_text", "type": "string_too_short",
                                       "payload": "PRIVATE_PAYLOAD"},
                                      {"field": "PRIVATE_FIELD", "type": "missing"}])
            raise RuntimeError("PRIVATE_PAYLOAD")
    _, cases = load_cases()
    rows = evaluate(cases[:2], Fails())
    assert rows[0]["schema_errors"] == [{"field": "deadline.raw_text", "type": "string_too_short"}]
    assert rows[1]["schema_errors"] == []
    assert "PRIVATE" not in str(rows)
