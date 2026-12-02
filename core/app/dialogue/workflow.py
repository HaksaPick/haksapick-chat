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
from app.dialogue.state_router import route_pending_reply, suppress_duplicate
from app.dialogue.preference_intent import route_explicit_preference
from app.dialogue.notice_intent import route_notice_lookup, route_grounded_search
from app.dialogue.condition_identity import introduces_duplicate, DUPLICATE_CONFIRMED_GUIDANCE


class DialogueState(TypedDict, total=False):
    request: DialogueRequest
    parsed: DialogueInterpretation
    response: DialogueResponse


def _state_route(request):
    result = route_pending_reply(request)
    reason = "pending_short_reply" if result else None
    if result is None:
        result = route_explicit_preference(request)
        if result is not None:
            reason = "explicit_preference_intent"
    if result is None:
        result = route_grounded_search(request)
        if result is not None:
            reason = "grounded_read_only_search"
    if result is None:
        result = route_notice_lookup(request)
        if result is not None:
            reason = "notice_lookup_unavailable"
    record(request.trace_id, "state_router", "ok", route="rule" if result else "interpreter",
           reason=reason)
    return result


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
        safe, reason = inspect_output(parsed, request)
        duplicate = suppress_duplicate(request, safe)
        if duplicate is not None:
            safe = duplicate.model_copy(update={"search_plan": safe.search_plan})
            reason = "duplicate_pending_proposal"
        elif introduces_duplicate(request, safe):
            safe = DialogueInterpretation(decision="no_change", assistant_message=DUPLICATE_CONFIRMED_GUIDANCE,
                                          search_plan=safe.search_plan)
            reason = "duplicate_confirmed_condition"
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

        def state_router(state: DialogueState) -> dict:
            parsed = _state_route(state["request"])
            return {"parsed": parsed} if parsed is not None else {}

        def after_state_router(state: DialogueState) -> str:
            return "output_guard" if "parsed" in state else "analyze"

        def analyze(state: DialogueState) -> dict:
            return {"parsed": _analyze(interpreter, state["request"])}

        def guard(state: DialogueState) -> dict:
            return {"parsed": _guard(state["request"], state["parsed"])}

        def route(state: DialogueState) -> str:
            return state["parsed"].decision

        def present(state: DialogueState) -> dict:
            return {"response": _response(state["request"], state["parsed"])}

        builder.add_node("state_router", state_router)
        builder.add_node("analyze", analyze)
        builder.add_node("output_guard", guard)
        for name in ("ask", "propose", "no_change"):
            builder.add_node(name, present)
            builder.add_edge(name, END)
        builder.add_edge(START, "state_router")
        builder.add_conditional_edges("state_router", after_state_router,
                                      {"output_guard": "output_guard", "analyze": "analyze"})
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
        parsed = _state_route(request)
        if parsed is None:
            parsed = _analyze(self.interpreter, request)
        return _response(request, _guard(request, parsed))
