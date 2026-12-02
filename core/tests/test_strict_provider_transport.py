"""Inspect real adapter request construction, without an external model call."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.llm.adapter import LangChainClaudeInterpreter, DirectClaudeInterpreter
from app.llm.adapter import dialogue_tool
from app.schemas.dialogue import DialogueRequest
from app.llm.budget import LocalBudget, PINNED_MODEL
from app.notice.claude import LangChainClaudeNoticeInterpreter, DirectClaudeNoticeInterpreter
from app.notice.recommendation_claude import (
    LangChainClaudeRecommendationInterpreter, DirectClaudeRecommendationInterpreter,
)


@pytest.mark.parametrize("adapter,name", [
    (LangChainClaudeInterpreter, "ModelInterpretation"),
    (DirectClaudeInterpreter, "dialogue_interpretation"),
    (LangChainClaudeNoticeInterpreter, "NoticeProviderInterpretation"),
    (DirectClaudeNoticeInterpreter, "NoticeProviderInterpretation"),
    (LangChainClaudeRecommendationInterpreter, "RecommendationProviderJudgment"),
    (DirectClaudeRecommendationInterpreter, "RecommendationProviderJudgment"),
])
def test_every_adapter_sends_provider_enforced_schema(monkeypatch, adapter, name):
    captured = []
    args = {"topic": "academic", "decision": "no_change", "assistant_message": "확인해 볼게요."}
    def generate(self, messages, **kwargs):
        captured.append(kwargs)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(
            content="", tool_calls=[{"name": name, "args": args, "id": "synthetic-call"}],
            response_metadata={"stop_reason": "tool_use"},
            usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}))])
    monkeypatch.setattr("langchain_anthropic.ChatAnthropic._generate", generate)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-not-a-real-key")
    client = Mock()
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    def create(**kwargs):
        captured.append(kwargs)
        return SimpleNamespace(stop_reason="tool_use", content=[SimpleNamespace(
            type="tool_use", name=name, input=args)],
            usage=SimpleNamespace(input_tokens=100, output_tokens=20))
    client.messages.create.side_effect = create
    monkeypatch.setattr("anthropic.Anthropic", Mock(return_value=client))
    budget = LocalBudget(2, 1_000_000)
    obj = (adapter(PINNED_MODEL, budget) if "Notice" not in adapter.__name__
           and "Recommendation" not in adapter.__name__ else adapter(budget=budget))
    obj._invoke("{}")
    assert len(captured) == 1
    tool = captured[0]["tools"][0]
    assert tool.get("strict") is True
    assert tool["name"] == name
    assert captured[0]["tool_choice"]["name"] == name
    assert captured[0]["tool_choice"].get("disable_parallel_tool_use") is True
    def check_schema(node):
        if isinstance(node, dict):
            assert not {"minimum", "maximum", "minLength", "maxLength", "maxItems"} & node.keys()
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False
                assert set(node.get("required", [])) == set(node.get("properties", {}))
            for value in node.values():
                check_schema(value)
        elif isinstance(node, list):
            for value in node:
                check_schema(value)
    check_schema(tool["input_schema"])


@pytest.mark.parametrize("message,independent", [
    ("AI나 인공지능 분야 인턴십 올라온 거 있어?", True),
    ("최근 장학금 공지를 찾아줘.", True),
    ("그 공지 내용을 보여줘.", False),
    ("방금 나온 공지 중에서 지원할 수 있는 건 있어?", False),
    ("앞으로도 AI 인턴 공지를 받고 싶어.", False),
])
def test_lookup_schema_requires_work_without_forcing_ambiguous_references(message, independent):
    req = DialogueRequest(message=message, preference_version=1, notice_search_enabled=True,
        confirmed_preferences={"conditions":[{"condition_id":"i","polarity":"include","text":"AI 인턴"}]})
    schema = dialogue_tool(req.model_dump_json())["input_schema"]
    nullable = any(v.get("type") == "null" for v in schema["properties"]["search_plan"]["anyOf"])
    assert nullable is not independent
    modes = set()
    for variant in schema["properties"]["search_plan"]["anyOf"]:
        if "$ref" in variant:
            plan = schema["$defs"][variant["$ref"].rsplit("/", 1)[-1]]
            field = plan["properties"]["operation"]
            modes.update(field.get("enum", [field.get("const")]))
    assert (modes == {"search","search_eligibility"}) is independent


@pytest.mark.parametrize("operation,extras", [
    ("search", {"notice_ids":["1"]}),
    ("details", {"period":"today","date_quote":"오늘"}),
    ("reason", {"site_name":"학과","source_quote":"학과 게시판"}),
    ("current", {"groups":[["AI"]]}),
    ("history", {"notice_ids":["1"]}),
])
def test_compiler_rejects_fields_for_incompatible_tasks(operation,extras):
    from app.dialogue.search_task import compile_search_task
    req=DialogueRequest(message="오늘 학과 게시판의 AI 공지를 확인해줘.",preference_version=0,
        notice_search_enabled=True,recent_notice_ids=["1"],today_kst="2026-12-01")
    task={"operation":operation,"groups":[["AI"]] if operation=="search" else [],
        "notice_ids":["1"] if operation in {"details","reason"} else [],**extras}
    with pytest.raises(ValueError): compile_search_task(task,req)


def test_provider_schema_rejects_empty_inner_search_groups():
    req = DialogueRequest(message="학교 소식이 궁금해", preference_version=0,notice_search_enabled=True)
    schema = dialogue_tool(req.model_dump_json())["input_schema"]
    for variant in schema["properties"]["search_plan"]["anyOf"]:
        if "$ref" not in variant:
            continue
        plan = schema["$defs"][variant["$ref"].rsplit("/", 1)[-1]]
        if "groups" in plan["properties"]:
            assert plan["properties"]["groups"]["items"].get("minItems") == 1


def test_new_lookup_has_one_task_kind_and_explicit_constraint_origin_fields():
    req = DialogueRequest(message="AI나 인공지능 분야 인턴십 올라온 거 있어?",
        preference_version=0,notice_search_enabled=True,academic_profile={"year":4})
    schema = dialogue_tool(req.model_dump_json())["input_schema"]
    properties = schema["$defs"]["ProviderSearchTask"]["properties"]
    assert set(properties["operation"]["enum"])=={"search","search_eligibility"}
    assert {"date_quote","source_quote","eligibility_quote","period"} <= properties.keys()
    assert "eligibility_check" not in properties
