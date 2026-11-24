"""LangGraph and pure Python share validation, output guard and metadata events."""
from __future__ import annotations

import time
from typing import TypedDict
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from app.llm.adapter import DialogueInterpreter
from app.guardrails.output import ModelInterpretation, inspect_output
from app.schemas.dialogue import DialogueInterpretation, DialogueRequest, DialogueResponse, validate_proposed_targets
from app.telemetry import record, traced_request


class DialogueState(TypedDict, total=False):
    request: DialogueRequest
    parsed: DialogueInterpretation
    response: DialogueResponse


def _analyze(interpreter, request):
    started = time.monotonic()
    try:
        result = interpreter.interpret(request)
        schema = ModelInterpretation if isinstance(result, ModelInterpretation) else DialogueInterpretation
        parsed = schema.model_validate(result)
    except Exception:
        record(request.trace_id, "analyze", "error")
        raise
    record(request.trace_id, "analyze", "ok", decision=parsed.decision,
           duration_ms=round((time.monotonic() - started) * 1000))
    return parsed


def _guard(request, parsed):
    started = time.monotonic()
    # Reject forged targets even when an output would otherwise be rewritten.
    try:
        validate_proposed_targets(request, parsed)
        record(request.trace_id, "schema_validation", "ok")
        safe, reason = inspect_output(parsed)
    except Exception:
        record(request.trace_id, "output_guard", "error")
        raise
    record(request.trace_id, "output_guard", "blocked" if reason else "ok",
           policy_id="LLM-OUTPUT-CONTENT", reason=reason,
           duration_ms=round((time.monotonic() - started) * 1000))
    return safe


def _response(request, parsed):
    validate_proposed_targets(request, parsed)
    response = DialogueResponse(**parsed.model_dump(), trace_id=request.trace_id)
    record(request.trace_id, "branch", "ok", decision=response.decision)
    return response


class LangGraphDialogueRunner:
    def __init__(self, interpreter: DialogueInterpreter):
        self.interpreter = interpreter
        builder = StateGraph(DialogueState)

        def analyze(state: DialogueState) -> dict:
            return {"parsed": _analyze(interpreter, state["request"])}

        def guard(state: DialogueState) -> dict:
            return {"parsed": _guard(state["request"], state["parsed"])}

        def route(state: DialogueState) -> str:
            return state["parsed"].decision

        def present(state: DialogueState) -> dict:
            return {"response": _response(state["request"], state["parsed"])}

        builder.add_node("analyze", analyze)
        builder.add_node("output_guard", guard)
        for name in ("ask", "propose", "no_change"):
            builder.add_node(name, present)
            builder.add_edge(name, END)
        builder.add_edge(START, "analyze")
        builder.add_edge("analyze", "output_guard")
        builder.add_conditional_edges("output_guard", route,
                                      {"ask": "ask", "propose": "propose", "no_change": "no_change"})
        self.graph = builder.compile()

    def run(self, request: DialogueRequest) -> DialogueResponse:
        with tracing_context(enabled=False):
            result = self.graph.invoke({"request": traced_request(request)}, {"recursion_limit": 10})
        return DialogueResponse.model_validate(result["response"])


class BasicDialogueRunner:
    def __init__(self, interpreter: DialogueInterpreter):
        self.interpreter = interpreter

    def run(self, request: DialogueRequest) -> DialogueResponse:
        request = traced_request(request)
        return _response(request, _guard(request, _analyze(self.interpreter, request)))
