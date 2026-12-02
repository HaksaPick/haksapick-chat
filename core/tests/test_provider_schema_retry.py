from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from app.llm.adapter import LangChainClaudeInterpreter, InvalidStructuredOutput, safe_parse_diagnostics, SYSTEM_PROMPT
from app.llm.budget import LocalBudget, PINNED_MODEL, BudgetExceeded
from app.schemas.dialogue import DialogueRequest
from app.schemas.model_dialogue import ModelInterpretation


def result(parsed=None, error=None, args=None):
    return {"parsed": parsed, "parsing_error": error,
            "raw": SimpleNamespace(usage_metadata={"input_tokens": 100, "output_tokens": 20},
                                   tool_calls=[{"args": args}] if args is not None else [],
                                   response_metadata={"stop_reason": "tool_use"})}


def request():
    return DialogueRequest(message="AI 인턴 조건 수정", preference_version=0)


def valid():
    return ModelInterpretation(topic="academic", decision="no_change", assistant_message="확인했어요.")


def test_one_schema_retry_is_budgeted_and_does_not_change_original_prompt():
    budget = LocalBudget(3, 1_000_000)
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, budget)
    adapter._invoke = Mock(side_effect=[result(error=ValueError("private")), result(valid())])
    assert adapter.interpret(request()).decision == "no_change"
    assert adapter._invoke.call_count == 2
    assert budget.snapshot()["attempts"] == 2
    assert adapter.system_prompt == SYSTEM_PROMPT


def test_two_invalid_outputs_fail_closed():
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, LocalBudget(3, 1_000_000))
    adapter._invoke = Mock(return_value=result(error=ValueError("private")))
    with pytest.raises(InvalidStructuredOutput):
        adapter.interpret(request())
    assert adapter._invoke.call_count == 2


def test_no_retry_after_transport_failure():
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, LocalBudget(3, 1_000_000))
    adapter._invoke = Mock(side_effect=TimeoutError())
    with pytest.raises(TimeoutError):
        adapter.interpret(request())
    assert adapter._invoke.call_count == 1


def test_retry_cannot_bypass_budget():
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, LocalBudget(1, 1_000_000))
    adapter._invoke = Mock(return_value=result(error=ValueError("private")))
    with pytest.raises(BudgetExceeded):
        adapter.interpret(request())
    assert adapter._invoke.call_count == 1


def test_diagnostics_do_not_log_untrusted_keys_values_or_error_messages():
    args = {"topic": "academic", "decision": "propose", "assistant_message": "private-text",
            "proposed_changes": [{"operation": "add", "condition": {
                "scope": "notices", "polarity": "include", "strength": "required",
                "text": "private-condition", "private-key": "private-value"}}]}
    info = safe_parse_diagnostics(result(error=ValueError("private-error"), args=args))
    assert any("strength_intent" in e["field"] for e in info["schema_errors"])
    assert "private" not in str(info)


def test_search_diagnostics_expose_only_fixed_contract_rule():
    args = {"topic":"academic", "decision":"no_change", "assistant_message":"private",
        "search_plan":{"mode":"details", "notice_ids":["1"], "eligibility_check":True}}
    info = safe_parse_diagnostics(result(error=ValueError("private"), args=args))
    assert info["schema_errors"] == [{"field":"search_plan", "type":"value_error",
        "rule":"invalid_eligibility_filter"}]
    assert "private" not in str(info)


def test_confirmed_required_update_and_pending_add_contract():
    parsed = ModelInterpretation.model_validate({
        "topic":"academic", "decision":"propose", "assistant_message":"변경안을 확인해 주세요.",
        "proposed_changes":[
            {"operation":"add", "condition":{"scope":"notices","polarity":"include",
             "strength_intent":"unspecified","text":"교내 장학금 신청 공지"}},
            {"operation":"update","target_condition_id":"real-confirmed-id",
             "condition":{"scope":"notices","polarity":"include","strength_intent":"required",
             "text":"신입 또는 학부생이 지원할 수 있는 AI 또는 LLM 관련 인턴 모집"}}]})
    assert parsed.proposed_changes[1].condition.strength_intent == "required"


def test_system_prompt_json_example_is_literal():
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.messages import SystemMessage
    prompt = ChatPromptTemplate.from_messages([
        SystemMessage(content=SYSTEM_PROMPT),
        ("human", "{context}"),
    ])
    assert prompt.input_variables == ["context"]
    assert prompt.format_messages(context="test")[0].content == SYSTEM_PROMPT


def test_current_lookup_cannot_end_with_saved_interest_acknowledgment():
    budget = LocalBudget(2, 1_000_000)
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, budget)
    req = DialogueRequest(message="AI나 인공지능 분야 인턴십 올라온 거 있어?",
        preference_version=1, notice_search_enabled=True, recent_notice_ids=["1"],
        confirmed_preferences={"conditions":[{"condition_id":"i","polarity":"include","text":"AI 인턴 모집"}]},
        recent_history=[{"role":"assistant","content":"앞서 공지 1건을 찾았어요."}])
    missing = ModelInterpretation(topic="academic", decision="no_change",
        assistant_message="이미 관심 조건에 저장돼 있어요.")
    found = ModelInterpretation(topic="academic", decision="no_change", assistant_message="찾아볼게요.",
        search_plan={"mode":"search","groups":[["AI","인턴"]]})
    adapter._invoke = Mock(side_effect=[result(missing), result(found)])
    assert adapter.interpret(req).search_plan is not None
    assert adapter._invoke.call_count == 2
    assert budget.snapshot()["attempts"] == 2


def test_repeated_missing_lookup_plan_fails_within_existing_retry_cap():
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, LocalBudget(2, 1_000_000))
    adapter._invoke = Mock(return_value=result(ModelInterpretation(topic="academic",decision="no_change",
        assistant_message="이미 관심 조건에 저장돼 있어요.")))
    with pytest.raises(InvalidStructuredOutput):
        adapter.interpret(DialogueRequest(message="AI 분야 인턴십 올라온 거 있어?",
            preference_version=1, notice_search_enabled=True))
    assert adapter._invoke.call_count == 2


@pytest.mark.parametrize("message", ["앞으로 AI 인턴 공지를 받고 싶어.",
    "공지 검색을 해줄 수 있어?", "내 정보는 어디서 볼 수 있어?"])
def test_nonlookup_acknowledgment_does_not_force_search_or_extra_call(message):
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, LocalBudget(1, 1_000_000))
    adapter._invoke = Mock(return_value=result(valid()))
    assert adapter.interpret(DialogueRequest(message=message,preference_version=0,
        notice_search_enabled=True)).search_plan is None
    assert adapter._invoke.call_count == 1


def test_independent_lookup_isolates_old_conversation_but_keeps_authoritative_state():
    import json
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, LocalBudget(1, 1_000_000))
    found = ModelInterpretation(topic="academic",decision="no_change",assistant_message="찾아볼게요.",
        search_plan={"mode":"search","groups":[["AI","인턴"]]})
    adapter._invoke = Mock(return_value=result(found))
    req = DialogueRequest(message="AI나 인공지능 분야 인턴십 올라온 거 있어?",
        preference_version=3,notice_search_enabled=True,recent_notice_ids=["1"],
        academic_profile={"year":4},confirmed_preferences={"conditions":[
            {"condition_id":"x","polarity":"exclude","strength":"required","text":"국가장학금"}]},
        recent_history=[{"role":"user","content":"그중 내 학년으로 지원할 수 있는 공지는?"},
                        {"role":"assistant","content":"조건에 맞는 후보가 없어요."}])
    before = req.model_dump_json()
    adapter.interpret(req)
    sent = json.loads(adapter._invoke.call_args.args[0])
    assert sent["recent_history"] == [] and sent["recent_notice_ids"] == []
    assert sent["academic_profile"]["year"] == 4
    assert sent["confirmed_preferences"] == req.confirmed_preferences.model_dump()
    assert req.model_dump_json() == before
