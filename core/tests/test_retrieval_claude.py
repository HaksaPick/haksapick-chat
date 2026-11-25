import json
import pytest

from app.llm.budget import LocalBudget
from app.notice.query_expansion_claude import ClaudeQueryExpander
from app.schemas.dialogue import ConfirmedPreferences
from evaluation.retrieval_public_run import load_public
from evaluation.retrieval_claude_run import evaluate


def preferences():
    return ConfirmedPreferences(conditions=[
        {"condition_id": "private-id", "text": "취업", "polarity": "include"},
        {"condition_id": "excluded", "text": "장학금", "polarity": "exclude"}])


def expander(monkeypatch, payload):
    instance = ClaudeQueryExpander(budget=LocalBudget(10, 1_000_000))
    def invoke(context):
        assert json.loads(context) == [{"index": 1, "text": "취업"}]
        return payload, 100, 50
    monkeypatch.setattr(instance, "_invoke", invoke)
    return instance


def test_alias_output_is_derived_and_budgeted(monkeypatch):
    p = preferences()
    before = p.model_dump()
    e = expander(monkeypatch, {"items": [{"index": 1, "aliases": ["채용"]}]})
    plan, usage = e.expand(p)
    assert plan[0].condition_id == "private-id" and plan[0].aliases == ("채용",)
    assert p.model_dump() == before
    assert e.budget.snapshot()["attempts"] == 1
    assert usage["estimated_micro_usd"] == 350


@pytest.mark.parametrize("payload", [
    None, {"items": []}, {"items": [{"index": 2, "aliases": ["채용"]}]},
    {"items": [{"index": 1, "aliases": ["취업"]}]},
    {"items": [{"index": 1, "aliases": ["채용", "채용"]}]},
    {"items": [{"index": 1, "aliases": [" "]}]},
])
def test_invalid_plan_is_not_used(monkeypatch, payload):
    e = expander(monkeypatch, payload)
    with pytest.raises(ValueError, match="invalid_expansion_output"):
        e.expand(preferences())
    assert e.budget.snapshot()["attempts"] == 1


def test_no_positive_conditions_no_call():
    e = ClaudeQueryExpander(budget=LocalBudget(1, 1_000_000))
    assert e.expand(ConfirmedPreferences())[0] == ()
    assert e.budget.snapshot()["attempts"] == 0


def test_compare_reuses_plan_for_both_orders_and_all_modes(monkeypatch):
    _, records, cases = load_public("development")
    e = ClaudeQueryExpander(budget=LocalBudget(8, 1_000_000))
    calls = []
    def invoke(context):
        items = json.loads(context)
        calls.append(items)
        assert all(set(row) == {"index", "text"} for row in items)
        return {"items": [{"index": row["index"], "aliases": []} for row in items]}, 100, 50
    monkeypatch.setattr(e, "_invoke", invoke)
    result = evaluate(records, cases, e)
    assert result["comparison_complete"] and len(calls) == len(cases)
    for order in ("original", "reversed"):
        summary = result[order]["summary"]
        assert summary["bm25_claude_char_bigram_positive_only"] == summary["bm25_char_bigram_positive_only"]


def test_failed_generation_excludes_claude_comparison(monkeypatch):
    _, records, cases = load_public("development")
    e = ClaudeQueryExpander(budget=LocalBudget(8, 1_000_000))
    monkeypatch.setattr(e, "_invoke", lambda context: (None, 100, 50))
    result = evaluate(records, cases, e)
    assert result["errors"] == len(cases) and not result["comparison_complete"]
    assert "bm25_claude_word_positive_only" not in result["original"]["summary"]
