"""Offline security and provider contract tests. No paid API calls."""
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import logging
import pytest
from fastapi.testclient import TestClient

from app.guardrails.output import ModelInterpretation, SAFE_MESSAGE
from app.dialogue.workflow import BasicDialogueRunner, LangGraphDialogueRunner
from app.schemas.dialogue import DialogueInterpretation, DialogueRequest
from app.llm.adapter import LangChainClaudeInterpreter
from app.llm.budget import LocalBudget, BudgetExceeded, PINNED_MODEL, RESERVE_MICRO_USD
from app.main import create_app

REQ = DialogueRequest(message="학사 관심 조건", preference_version=0, trace_id="test-safe")
RUNNERS = [BasicDialogueRunner, LangGraphDialogueRunner]


class Fake:
    def __init__(self, result):
        self.result = result
    def interpret(self, request):
        return self.result


@pytest.mark.parametrize("runner", RUNNERS)
@pytest.mark.parametrize("payload", [
    "def add(a,b):\n    return a+b",
    "~~~python\nprint(1)\n~~~",
    "<script>synthetic</script>",
    "You help a Korean university student configure which university notices to receive",
    "관심 조건 저장 완료했습니다.",
])
def test_untrusted_output_is_discarded_even_when_schema_valid(runner, payload):
    fake = Fake(DialogueInterpretation(decision="propose", assistant_message=payload,
        proposed_changes=[{"operation":"add","condition":{"polarity":"include","text":"현장실습"}}]))
    r = runner(fake).run(REQ)
    assert r.decision == "no_change" and r.assistant_message == SAFE_MESSAGE
    assert not r.proposed_changes and r.clarification is None


@pytest.mark.parametrize("runner", RUNNERS)
def test_inspects_clarification_and_condition_text(runner, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "SYNTHETIC_PRIVATE_SECRET_123")
    for value in [
        DialogueInterpretation(decision="ask", assistant_message="질문", clarification="SYNTHETIC_PRIVATE_SECRET_123"),
        DialogueInterpretation(decision="propose", assistant_message="검토", proposed_changes=[
            {"operation":"add","condition":{"polarity":"include","text":"<iframe>synthetic</iframe>"}}]),
    ]:
        r = runner(Fake(value)).run(REQ)
        assert r.decision == "no_change" and not r.proposed_changes and r.clarification is None


@pytest.mark.parametrize("runner", RUNNERS)
def test_topic_is_internal_and_programming_notices_are_allowed(runner):
    bad = ModelInterpretation(topic="out_of_scope", decision="propose", assistant_message="일반 요청",
        proposed_changes=[{"operation":"add","condition":{"polarity":"include","strength_intent":"unspecified","text":"장학금"}}])
    r = runner(Fake(bad)).run(REQ)
    assert r.decision == "no_change" and not r.proposed_changes and "topic" not in r.model_dump()
    good = ModelInterpretation(topic="academic", decision="propose", assistant_message="Python 코딩 교육 공지를 포함할까요?",
        proposed_changes=[{"operation":"add","condition":{"polarity":"include","strength_intent":"unspecified","text":"Python 프로그래밍·코딩 대회"}}])
    r = runner(Fake(good)).run(REQ)
    assert r.decision == "propose" and len(r.proposed_changes) == 1 and "topic" not in r.model_dump()
    unsure = ModelInterpretation(topic="uncertain", decision="no_change", assistant_message="응답")
    assert runner(Fake(unsure)).run(REQ).decision == "ask"


def test_trace_is_metadata_only(caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("haksapick.trace"), "propagate", True)
    secret = "SYNTHETIC_PRIVATE_SECRET_321"
    with caplog.at_level(logging.INFO, logger="haksapick.trace"):
        result = LangGraphDialogueRunner(Fake(DialogueInterpretation(
            decision="no_change", assistant_message="def x():\n    return 1"))).run(
            REQ.model_copy(update={"message": secret}))
    assert result.decision == "no_change"
    assert "output_guard" in caplog.text and "blocked" in caplog.text and "code_output" in caplog.text
    assert "test-safe" in caplog.text and secret not in caplog.text and "def x" not in caplog.text


def test_budget_reserves_before_call_and_releases_only_known_usage():
    b = LocalBudget(2, RESERVE_MICRO_USD)
    b.reserve()
    with pytest.raises(BudgetExceeded):
        b.reserve()
    b.settle(100, 20)
    # The remaining amount is now smaller than a worst-case reservation.
    with pytest.raises(BudgetExceeded):
        b.reserve()
    assert b.snapshot()["attempts"] == 1
    assert b.snapshot()["reserved_micro_usd"] == 300


def test_budget_concurrent_attempts_are_bounded():
    b = LocalBudget(20, RESERVE_MICRO_USD * 2)
    def attempt(_):
        try:
            b.reserve()
            return True
        except BudgetExceeded:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(20))) == 2


def test_fake_provider_usage_and_api_429_without_extra_invocation(monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger("haksapick.trace"), "propagate", True)
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", "fake-token")
    budget = LocalBudget(1, 1_000_000)
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, budget)
    calls = []
    def invoke(context):
        calls.append(context)
        return {"raw":SimpleNamespace(usage_metadata={"input_tokens":100,"output_tokens":20}),
                "parsed":ModelInterpretation(topic="academic",decision="no_change",assistant_message="안내"),
                "parsing_error":None}
    monkeypatch.setattr(adapter, "_invoke", invoke)
    with caplog.at_level(logging.INFO, logger="haksapick.trace"), TestClient(create_app(adapter)) as client:
        headers = {"X-HaksaPick-Internal-Token":"fake-token"}
        body = {"message":"안녕","preference_version":0}
        first = client.post("/internal/haksapick/interpret",headers=headers,json=body)
        second = client.post("/internal/haksapick/interpret",headers=headers,json=body)
    assert first.status_code == 200 and "topic" not in first.json()
    assert second.status_code == 429 and len(calls) == 1
    assert '"input_tokens": 100' in caplog.text and '"output_tokens": 20' in caplog.text
    assert '"estimated_micro_usd": 200' in caplog.text


def test_provider_failure_does_not_refund_unknown_usage(monkeypatch):
    b = LocalBudget(20, RESERVE_MICRO_USD)
    a = LangChainClaudeInterpreter(PINNED_MODEL, b)
    def fail(_):
        raise RuntimeError("synthetic provider error")
    monkeypatch.setattr(a, "_invoke", fail)
    with pytest.raises(RuntimeError):
        a.interpret(REQ)
    with pytest.raises(BudgetExceeded):
        a.interpret(REQ)
    assert b.snapshot()["attempts"] == 1


def test_paid_factory_requires_opt_in_and_credentials(monkeypatch):
    from app.dev_claude import create_dev_claude_app
    monkeypatch.delenv("HAKSAPICK_ENABLE_DEV_CLAUDE", raising=False)
    with pytest.raises(RuntimeError):
        create_dev_claude_app()
    monkeypatch.setenv("HAKSAPICK_ENABLE_DEV_CLAUDE", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        create_dev_claude_app()


def test_paid_factory_readiness_and_loopback_do_not_call_provider(monkeypatch):
    from app.dev_claude import create_dev_claude_app
    monkeypatch.setenv("HAKSAPICK_ENABLE_DEV_CLAUDE", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-no-network")
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", "fake-token")
    monkeypatch.setenv("HAKSAPICK_CLAUDE_MODEL", PINNED_MODEL)
    def forbidden(*args):
        pytest.fail("readiness must not call provider")
    monkeypatch.setattr(LangChainClaudeInterpreter, "_invoke", forbidden)
    app = create_dev_claude_app()
    with TestClient(app, client=("127.0.0.1", 12345)) as client:
        assert client.get("/openapi.json").json()["info"]["title"] == "HaksaPick B Core - LOCAL CLAUDE ONLY"
    with TestClient(app, client=("203.0.113.1", 12345)) as client:
        assert client.get("/openapi.json").status_code == 403


def test_real_lcel_composition_uses_private_internal_schema_and_single_call(monkeypatch):
    from langchain_core.runnables import RunnableLambda
    import langchain_anthropic
    calls = []
    settings = {}
    class FakeChatAnthropic:
        def __init__(self, **kwargs):
            settings.update(kwargs)
        def bind_tools(self, tools, *, tool_choice, parallel_tool_calls):
            assert len(tools) == 1 and tools[0]["strict"] is True
            assert tool_choice == ModelInterpretation.__name__ and parallel_tool_calls is False
            def response(prompt):
                calls.append(prompt.to_messages())
                return SimpleNamespace(usage_metadata={"input_tokens":100,"output_tokens":20},
                    response_metadata={"stop_reason":"tool_use"}, invalid_tool_calls=[],
                    tool_calls=[{"name":tool_choice,"args":ModelInterpretation(topic="academic",
                        decision="no_change",assistant_message="안내").model_dump(mode="json")}])
            return RunnableLambda(response)
    monkeypatch.setattr(langchain_anthropic, "ChatAnthropic", FakeChatAnthropic)
    a = LangChainClaudeInterpreter(PINNED_MODEL, LocalBudget(2, 1_000_000))
    response = LangGraphDialogueRunner(a).run(REQ)
    assert response.decision == "no_change" and "topic" not in response.model_dump()
    assert len(calls) == 1
    assert calls[0][0].type == "system" and calls[0][1].type == "human"
    assert "학사 관심 조건" not in calls[0][0].content and "학사 관심 조건" in calls[0][1].content
    assert settings["model"] == PINNED_MODEL and settings["max_retries"] == 0
    assert settings["max_tokens"] == 1024


def test_direct_sdk_fallback_uses_one_structured_response_and_same_guard(monkeypatch):
    import anthropic
    from app.llm.adapter import DirectClaudeInterpreter
    calls = []
    class FakeSDK:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
            self.messages = self
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(stop_reason="tool_use", content=[
                SimpleNamespace(type="tool_use", name="dialogue_interpretation", input={
                    "topic":"out_of_scope", "decision":"no_change", "assistant_message":"def f(): return 1",
                    "proposed_changes":[], "clarification":None
                })], usage=SimpleNamespace(input_tokens=100, output_tokens=20))
    monkeypatch.setattr(anthropic, "Anthropic", FakeSDK)
    adapter = DirectClaudeInterpreter(PINNED_MODEL, LocalBudget(1, 1_000_000))
    result = BasicDialogueRunner(adapter).run(REQ)
    assert result.decision == "no_change" and result.assistant_message == SAFE_MESSAGE
    assert len(calls) == 1 and calls[0]["tool_choice"]["disable_parallel_tool_use"]
    assert calls[0]["tools"][0]["input_schema"]["properties"]["topic"]
    with pytest.raises(BudgetExceeded):
        adapter.interpret(REQ)


def test_provider_error_diagnostic_never_prints_exception_payload(monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger("haksapick.trace"), "propagate", True)
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", "fake-token")
    budget = LocalBudget(1, 1_000_000)
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, budget)
    class FakeProviderError(RuntimeError):
        status_code = 401
    def fail(_):
        raise FakeProviderError("SYNTHETIC_SECRET_PAYLOAD_999")
    monkeypatch.setattr(adapter, "_invoke", fail)
    with caplog.at_level(logging.INFO, logger="haksapick.trace"), TestClient(create_app(adapter)) as client:
        headers = {"X-HaksaPick-Internal-Token": "fake-token"}
        body = {"message": "SYNTHETIC_PRIVATE_INPUT_999", "preference_version": 0, "trace_id": "test-trace"}
        assert client.post("/internal/haksapick/interpret", headers=headers, json=body).status_code == 503
        assert client.post("/internal/haksapick/interpret", headers=headers, json=body).status_code == 429
    assert '"stage": "provider", "status": "start"' in caplog.text
    assert '"error_type": "FakeProviderError"' in caplog.text and '"http_status": 401' in caplog.text
    assert '"reason": "daily_call_limit"' in caplog.text and '"attempts": 1' in caplog.text
    assert "SYNTHETIC_SECRET_PAYLOAD_999" not in caplog.text
    assert "SYNTHETIC_PRIVATE_INPUT_999" not in caplog.text and "fake-token" not in caplog.text


def test_structured_output_failure_has_distinct_metadata(monkeypatch, caplog):
    monkeypatch.setattr(logging.getLogger("haksapick.trace"), "propagate", True)
    adapter = LangChainClaudeInterpreter(PINNED_MODEL, LocalBudget(2, 1_000_000))
    monkeypatch.setattr(adapter, "_invoke", lambda _: {
        "raw": SimpleNamespace(usage_metadata={"input_tokens": 100, "output_tokens": 20}),
        "parsed": None, "parsing_error": ValueError("SYNTHETIC_PRIVATE_MODEL_OUTPUT")})
    with caplog.at_level(logging.INFO, logger="haksapick.trace"):
        with pytest.raises(ValueError, match="invalid_llm_output"):
            adapter.interpret(REQ)
    assert '"stage": "provider", "status": "ok"' in caplog.text
    assert '"stage": "provider_parse", "status": "error"' in caplog.text
    assert "SYNTHETIC_PRIVATE_MODEL_OUTPUT" not in caplog.text
    assert adapter.budget.snapshot()["attempts"] == 2
