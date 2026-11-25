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
    expected = dict(case["expected"], deadline_kind="unknown", deadline_date=None)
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
