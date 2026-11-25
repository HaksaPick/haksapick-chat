import argparse
from decimal import Decimal

import pytest

from app.notice.recommendation_baseline import LexicalRecommendationInterpreter
from evaluation.recommendation_run import authorize, build_request, evaluate, load_cases, summarize


def test_dataset_contract_and_offline_baseline():
    _, cases = load_cases()
    assert sum(c["split"] == "development" for c in cases) == 12
    assert sum(c["split"] == "holdout" for c in cases) == 6
    rows = evaluate(cases, LexicalRecommendationInterpreter())
    summary = summarize(rows)
    assert summary["cases"] == 18
    assert summary["errors"] == 0
    assert summary["input_tokens"]["sum"] == 0
    assert summary["strict_matches"] < 18
    assert summary["relevance_recall"] < 1
    assert next(r for r in rows if r["case_id"] == "r01")["actual"]["bucket"] == "recommend"
    assert next(r for r in rows if r["case_id"] == "r02")["actual"]["bucket"] == "ineligible"


def test_gold_is_not_in_request():
    _, cases = load_cases()
    req = build_request(cases[0]).model_dump()
    assert set(req) == {"notice", "analysis", "preference_version", "confirmed_preferences", "academic_profile"}
    assert "expected" not in req and "rationale" not in req


def test_errors_count_in_denominator():
    _, cases = load_cases()
    class Failing:
        def interpret(self, request):
            raise ValueError("PRIVATE_VALUE")
    rows = evaluate(cases[:2], Failing())
    summary = summarize(rows)
    assert summary["errors"] == 2 and summary["strict_matches"] == 0
    assert summary["relevance_recall"] == 0
    assert all(v == 0 for v in summary["field_accuracy"].values())
    assert "PRIVATE_VALUE" not in str(rows)


def args(**updates):
    values = dict(engine="claude", allow_paid=True, confirm_reviewed=True, review_sha="hash",
                  reviewer="local-reviewer", max_calls=12, budget_usd=Decimal("1"))
    return argparse.Namespace(**(values | updates))


@pytest.mark.parametrize("change", [
    {"allow_paid": False}, {"confirm_reviewed": False}, {"review_sha": "wrong"},
    {"reviewer": ""}, {"max_calls": None}, {"budget_usd": None},
])
def test_paid_gate_requires_review_and_limits(monkeypatch, change):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-test-key")
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(ValueError, match="paid_run_requires"):
        authorize(args(**change), "hash", 12)


def test_paid_gate_rejects_ci_and_insufficient_limits(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("CI", "true")
    with pytest.raises(ValueError, match="paid_run_requires"):
        authorize(args(), "hash", 12)
    monkeypatch.delenv("CI")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(ValueError, match="insufficient"):
        authorize(args(max_calls=11), "hash", 12)
    with pytest.raises(ValueError, match="insufficient"):
        authorize(args(budget_usd=Decimal("0.42")), "hash", 12)
    assert authorize(args(), "hash", 12).snapshot()["attempts"] == 0
