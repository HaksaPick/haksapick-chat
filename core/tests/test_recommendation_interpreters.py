from app.llm.structured import strict_tool
import json
import sys
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest

from app.llm.budget import LocalBudget, MAX_RECOMMENDATION_OUTPUT_TOKENS, reservation_for
from app.notice.recommendation import apply_policy, RecommendationError
from app.notice.recommendation_baseline import LexicalRecommendationInterpreter
from app.notice.recommendation_claude import (
    LangChainClaudeRecommendationInterpreter, DirectClaudeRecommendationInterpreter,
    TOOL_NAME, DATA_PREFIX, PROMPT, evidence_catalog,
)
from app.schemas.recommendation import RecommendationJudgment, RecommendationWireJudgment, RecommendationProviderJudgment
from test_recommendation_policy import inputs, judgment, NOW


def test_lexical_baseline_simple_requirements():
    req = inputs()
    j = LexicalRecommendationInterpreter().interpret(req)
    assert j.relevance == "medium"
    assert j.eligibility == "met_stated_requirements"
    assert apply_policy(req, j, NOW).primary_bucket == "recommend"


def test_baseline_never_hard_excludes_on_title():
    req = inputs([{"condition_id": "e", "polarity": "exclude", "strength": "required",
                   "text": "현장실습"}])
    j = LexicalRecommendationInterpreter().interpret(req)
    assert j.conditions[1].match == "unknown"
    assert apply_policy(req, j, NOW).primary_bucket == "review"


def test_baseline_missing_profile_and_nonmatch_unknown():
    req = inputs()
    prefs = req.confirmed_preferences.model_copy(update={"conditions": [
        req.confirmed_preferences.conditions[0].model_copy(update={"text": "인턴십"})]})
    req = req.model_copy(update={"confirmed_preferences": prefs,
                                "academic_profile": req.academic_profile.model_copy(update={"year": None})})
    j = LexicalRecommendationInterpreter().interpret(req)
    assert j.relevance == j.eligibility == "unknown"
    assert apply_policy(req, j, NOW).primary_bucket == "review"


@pytest.fixture(params=[LangChainClaudeRecommendationInterpreter, DirectClaudeRecommendationInterpreter])
def provider(request, monkeypatch):
    raw = judgment().model_dump(mode="json")
    raw.pop("eligibility_evidence")
    raw["eligibility_requirement_ids"] = [1]
    raw["conditions"] = {c["condition_id"]: {k: v for k, v in c.items() if k != "condition_id"}
                         for c in raw["conditions"]}
    state = NS(output=raw, stop="tool_use",
               name=TOOL_NAME, count=1, invoked=0, messages=None, kwargs={}, fail=False, trace=[])
    def tracing_context(**kwargs):
        state.trace.append(kwargs)
        return nullcontext()
    monkeypatch.setitem(sys.modules, "langsmith", NS(tracing_context=tracing_context))
    def response():
        state.invoked += 1
        if state.fail:
            raise RuntimeError("PRIVATE_SYNTHETIC_VALUE")
        return state.output
    class FakeLC:
        def __init__(self, **kwargs):
            state.kwargs = kwargs
        def bind_tools(self, schemas, **kwargs):
            assert schemas[0]["strict"] is True
            assert schemas[0]["input_schema"] == strict_tool(RecommendationProviderJudgment)["input_schema"]
            assert kwargs == {"tool_choice": TOOL_NAME, "parallel_tool_calls": False}
            return self
        def invoke(self, messages):
            state.messages = messages
            output = response()
            return NS(tool_calls=[{"name": state.name, "args": output}] * state.count,
                      invalid_tool_calls=[], response_metadata={"stop_reason": state.stop},
                      usage_metadata={"input_tokens": 100, "output_tokens": 50})
    class FakeSDK:
        def __init__(self, **kwargs):
            state.kwargs = kwargs
            self.messages = NS(create=self.create)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def create(self, **kwargs):
            state.kwargs.update(kwargs)
            state.messages = [("system", kwargs["system"]), ("human", kwargs["messages"][0]["content"])]
            assert kwargs["tools"][0]["strict"] is True
            assert kwargs["tools"][0]["input_schema"] == strict_tool(RecommendationProviderJudgment)["input_schema"]
            assert kwargs["tool_choice"]["disable_parallel_tool_use"] is True
            output = response()
            return NS(content=[NS(type="tool_use", name=state.name, input=output)] * state.count,
                      stop_reason=state.stop, usage=NS(input_tokens=100, output_tokens=50))
    monkeypatch.setitem(sys.modules, "langchain_anthropic", NS(ChatAnthropic=FakeLC))
    monkeypatch.setitem(sys.modules, "anthropic", NS(Anthropic=FakeSDK))
    budget = LocalBudget(1, 1_000_000)
    return request.param(budget=budget), state, budget


def test_provider_contract_and_budget(provider):
    adapter, state, budget = provider
    req = inputs()
    result = adapter.interpret(req)
    assert apply_policy(req, result, NOW).primary_bucket == "recommend"
    assert state.messages[0] == ("system", PROMPT)
    context = json.loads(state.messages[1][1][len(DATA_PREFIX):])
    assert set(context) == {"notice", "analysis", "conditions", "profile", "evidence_catalog", "institution_context"}
    assert set(context["notice"]) == {"notice_id", "title", "content"}
    assert context["profile"] == {"year": 4, "enrollment_status": "enrolled"}
    assert context["analysis"]["requirements"][0]["requirement_id"] == 1
    assert result.eligibility_evidence == req.analysis.interpretation.requirements[0].evidence
    assert state.trace == [{"enabled": False}]
    assert state.kwargs["max_retries"] == 0
    assert state.kwargs["max_tokens"] == MAX_RECOMMENDATION_OUTPUT_TOKENS
    assert budget.snapshot()["reserved_micro_usd"] == 450
    with pytest.raises(RecommendationError, match="recommendation_budget_blocked"):
        adapter.interpret(req)
    assert state.invoked == 1


def test_personal_budget_reason_settlement_and_identity_privacy(provider, tmp_path, caplog):
    from app.llm.fair_budget import FairLedger
    from app.llm.budget import BudgetExceeded
    adapter, state, _ = provider
    global_budget = FairLedger(10, 10_000_000, str(tmp_path / 'ledger'), 'day')
    adapter.budget = global_budget.for_user('owner-not-for-model', 1, 1_000_000)
    adapter.interpret(inputs())
    assert global_budget._row(adapter.budget.subject) == (1, 450, 450)
    with pytest.raises(BudgetExceeded, match='user_daily_call_limit'):
        adapter.interpret(inputs())
    assert state.invoked == 1
    assert 'owner-not-for-model' not in str(state.messages)
    assert 'owner-not-for-model' not in caplog.text


@pytest.mark.parametrize("field,value", [
    ("stop", "max_tokens"), ("count", 0), ("count", 2), ("name", "delete_preferences"),
])
def test_invalid_provider_output_fails_closed(provider, field, value):
    adapter, state, _ = provider
    setattr(state, field, value)
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(inputs())


@pytest.mark.parametrize("change", [
    {"notice_id": "other"}, {"conditions": []}, {"primary_bucket": "recommend"},
    {"profile_fields": ["completed_credits"]},
])
def test_semantic_contract_rejected(provider, change):
    adapter, state, _ = provider
    state.output.update(change)
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(inputs())


def test_failed_provider_keeps_reservation_without_payload(provider, caplog):
    adapter, state, budget = provider
    state.fail = True
    with pytest.raises(RecommendationError, match="recommendation_provider_failed"):
        adapter.interpret(inputs())
    assert budget.snapshot()["reserved_micro_usd"] == reservation_for(MAX_RECOMMENDATION_OUTPUT_TOKENS)
    assert "PRIVATE_SYNTHETIC_VALUE" not in caplog.text


def test_extended_budget_reserve_and_settle():
    budget = LocalBudget(2, 1_000_000)
    budget.reserve(max_output_tokens=8192)
    assert budget.snapshot()["reserved_micro_usd"] == 440960
    budget.settle(1000, 4000, max_output_tokens=8192)
    assert budget.snapshot()["reserved_micro_usd"] == 22000


@pytest.mark.parametrize("change,reason", [
    ({"PRIVATE_FIELD": "PRIVATE_VALUE"}, "schema_validation_failed"),
    ({"eligibility": "eligible"}, "schema_validation_failed"),
    ({"profile_fields": ["completed_credits"]}, "missing_profile_fact"),
    ({"eligibility_requirement_ids": [2]}, "invalid_eligibility_requirement_ids"),
    ({"eligibility_requirement_ids": []}, "eligibility_requirement_coverage_mismatch"),
    ({"eligibility_requirement_ids": [1, 1]}, "invalid_eligibility_requirement_ids"),
    ({"eligibility_requirement_ids": [True]}, "schema_validation_failed"),
    ({"eligibility_evidence": []}, "schema_validation_failed"),
])
def test_safe_contract_diagnostics(provider, caplog, change, reason):
    adapter, state, _ = provider
    state.output.update(change)
    with caplog.at_level("INFO", logger="haksapick.trace"):
        with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
            adapter.interpret(inputs())
    events = [json.loads(r.getMessage()) for r in caplog.records if r.name == "haksapick.trace"]
    assert any(e.get("reason") == reason for e in events)
    assert "PRIVATE_FIELD" not in caplog.text and "PRIVATE_VALUE" not in caplog.text
    if "PRIVATE_FIELD" in change:
        assert any(e.get("schema_errors") == [{"field": "other", "type": "extra_forbidden"}]
                   for e in events)


def test_keyed_condition_contract(provider):
    adapter, state, _ = provider
    assert set(state.output["conditions"]) == {"i"}
    assert adapter.interpret(inputs()).conditions[0].condition_id == "i"


def test_unknown_condition_key_rejected(provider):
    adapter, state, _ = provider
    state.output["conditions"] = {"other": state.output["conditions"]["i"]}
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(inputs())


def test_relevance_evidence_reuses_matched_condition(provider):
    adapter, state, _ = provider
    state.output["relevance_evidence"] = []
    j = adapter.interpret(inputs())
    assert j.relevance_evidence == j.conditions[0].evidence


def test_impossible_conflict_corrected_without_changing_matches(provider):
    adapter, state, _ = provider
    state.output["condition_conflict"] = True
    j = adapter.interpret(inputs())
    assert j.condition_conflict is False
    assert j.conditions[0].match == "matched"


def test_root_diagnostic_specific_code(provider, caplog):
    adapter, state, _ = provider
    state.output["relevance_evidence"] = []
    state.output["conditions"]["i"].update(match="unknown", evidence=[])
    with caplog.at_level("INFO", logger="haksapick.trace"):
        with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
            adapter.interpret(inputs())
    events = [json.loads(r.getMessage()) for r in caplog.records if r.name == "haksapick.trace"]
    assert any(e.get("schema_errors") == [{"field": "root", "type": "relevance_evidence_required"}]
               for e in events)


def test_dynamic_condition_key_not_logged(provider, caplog):
    adapter, state, _ = provider
    state.output["conditions"] = {"PRIVATE_KEY": {"match": "invalid", "reason": "x", "evidence": []}}
    with caplog.at_level("INFO", logger="haksapick.trace"):
        with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
            adapter.interpret(inputs())
    assert "PRIVATE_KEY" not in caplog.text


def test_reused_evidence_still_validated(provider):
    adapter, state, _ = provider
    state.output["relevance_evidence"] = []
    state.output["conditions"]["i"]["evidence"] = [{"field": "title", "quote": "원문에 없는 근거"}]
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(inputs())


def test_low_relevance_does_not_override_grounded_include(provider):
    adapter, state, _ = provider
    state.output.update(relevance="low", relevance_reason="지원 자격 없음",
                        eligibility="unmet")
    j = adapter.interpret(inputs())
    assert j.relevance == "medium"
    assert j.eligibility == "unmet"
    assert j.relevance_evidence == j.conditions[0].evidence
    assert apply_policy(inputs(), j, NOW).primary_bucket == "ineligible"


def test_fabricated_relevance_not_hidden_by_correction(provider):
    adapter, state, _ = provider
    state.output.update(relevance="low", relevance_evidence=[{"field": "title", "quote": "없는 원문"}])
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(inputs())


def test_informational_uses_verified_common_evidence(provider):
    from evaluation.recommendation_run import build_request, load_cases
    adapter, state, _ = provider
    case = next(c for c in load_cases()[1] if c["case_id"] == "r12")
    req = build_request(case)
    ev = {"field": "title", "quote": req.notice.title}
    state.output.update(notice_id=req.notice.notice_id, relevance_evidence=[ev],
                        eligibility="not_applicable", eligibility_requirement_ids=[],
                        eligibility_reason="정보성 공지", profile_fields=[],
                        conditions={"i": {"match": "matched", "reason": "관련", "evidence": [ev]}})
    j = adapter.interpret(req)
    assert j.eligibility_evidence == req.analysis.interpretation.kind_evidence
    assert j.eligibility == "not_applicable"


def test_met_requires_all_requirement_references(provider):
    from app.notice.analysis import analyze_notice
    from evaluation.recommendation_run import FixedCommonAnalysis
    adapter, state, _ = provider
    req = inputs()
    # Add a distinct grounded requirement fact using the existing title.
    # This is a structural coverage test, not semantic gold data.
    interp = req.analysis.interpretation.model_dump(mode="json")
    interp["requirements"].append({"text": "추가 검증용 근거",
                                   "evidence": [{"field": "title", "quote": req.notice.title}]})
    req = req.model_copy(update={"analysis": analyze_notice(req.notice, FixedCommonAnalysis(interp))})
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(req)


def test_equivalent_condition_array_is_validated(provider):
    adapter, state, _ = provider
    state.output["conditions"] = [{"condition_id": cid, **value}
                                  for cid, value in state.output["conditions"].items()]
    assert adapter.interpret(inputs()).conditions[0].condition_id == "i"


@pytest.mark.parametrize("mode", ["duplicate", "missing", "wrong", "bad_evidence"])
def test_condition_array_rejects_invalid_identity_or_evidence(provider, mode):
    adapter, state, _ = provider
    item = {"condition_id": "i", **state.output["conditions"]["i"]}
    entries = [item]
    if mode == "duplicate":
        entries.append(dict(item))
    elif mode == "missing":
        item.pop("condition_id")
    elif mode == "wrong":
        item["condition_id"] = "other"
    else:
        item["evidence"] = [{"field": "title", "quote": "원문에 없는 근거"}]
    state.output["conditions"] = entries
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(inputs())


def test_provider_schema_declares_fixed_condition_array():
    schema = RecommendationProviderJudgment.model_json_schema()
    assert schema["properties"]["conditions"]["type"] == "array"
    assert "condition_id" in schema["$defs"]["ProviderCondition"]["required"]


@pytest.mark.parametrize("shape", ["object", "array"])
def test_json_encoded_conditions_are_losslessly_decoded(provider, shape):
    adapter, state, _ = provider
    entries = state.output["conditions"]
    if shape == "array":
        entries = [{"condition_id": cid, **item} for cid, item in entries.items()]
    state.output["conditions"] = json.dumps(entries)
    assert adapter.interpret(inputs()).conditions[0].condition_id == "i"


@pytest.mark.parametrize("invalid", ['{"i":{},"i":{}}', 'null', '"[]"', 'not json', '[]'])
def test_invalid_encoded_conditions_fail_closed(provider, invalid):
    adapter, state, _ = provider
    state.output["conditions"] = invalid
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(inputs())


def test_provider_reference_schema():
    schema = RecommendationProviderJudgment.model_json_schema()
    assert schema["properties"]["relevance_evidence"]["items"]["type"] == "integer"
    assert schema["$defs"]["ProviderCondition"]["properties"]["evidence"]["items"]["type"] == "integer"


def test_reference_catalog_contains_only_exact_bounded_source_spans():
    req = inputs()
    entries = evidence_catalog(req)
    assert entries[0] == {"id": 1, "field": "title", "quote": req.notice.title}
    assert len(entries) <= 64
    for e in entries:
        assert e["quote"] in (req.notice.title if e["field"] == "title" else req.notice.content)


def test_reference_transport_reconstructs_exact_quotes(provider):
    adapter, state, _ = provider
    state.output["relevance_evidence"] = [1]
    state.output["conditions"]["i"]["evidence"] = [1]
    result = adapter.interpret(inputs())
    assert result.relevance_evidence[0].quote == inputs().notice.title
    assert result.conditions[0].evidence == result.relevance_evidence


@pytest.mark.parametrize("bad", [[999], [0], [True], ["1"], [1, 1]])
def test_invalid_evidence_reference_rejected(provider, bad):
    adapter, state, _ = provider
    state.output["conditions"]["i"]["evidence"] = bad
    with pytest.raises(RecommendationError, match="invalid_recommendation_output"):
        adapter.interpret(inputs())
