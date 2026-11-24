"""Internal Core HTTP boundary. Only an authenticated Backend should call this."""
from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.dialogue.workflow import LangGraphDialogueRunner
from app.llm.adapter import DialogueInterpreter, LangChainClaudeInterpreter
from app.llm.budget import BudgetExceeded
from app.telemetry import record, traced_request
from app.schemas.dialogue import DialogueRequest, DialogueResponse
from app.security import InternalRequestBoundary, ContextLimit, provider_slots, serialize_context

logger = logging.getLogger("haksapick.api")


def create_app(interpreter: DialogueInterpreter | None = None) -> FastAPI:
    app = FastAPI(title="HaksaPick B Core", version="0.1.0")

    app.add_middleware(InternalRequestBoundary)
    slots = provider_slots()

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError):
        # Default validation errors can echo the offending input (including history).
        # Return only a stable error code, never values, field names or exception text.
        return JSONResponse(status_code=422, content={"detail": "invalid_request"})

    @app.post("/internal/haksapick/interpret", response_model=DialogueResponse)
    def interpret(request: DialogueRequest) -> DialogueResponse:
        request = traced_request(request)
        try:
            serialize_context(request)
        except ContextLimit:
            record(request.trace_id, "input_guard", "blocked", reason="context_limit")
            raise HTTPException(status_code=413, detail="context_limit") from None
        if not slots.acquire(blocking=False):
            record(request.trace_id, "input_guard", "blocked", reason="capacity_limit")
            raise HTTPException(status_code=429, detail="core_capacity_limit")
        record(request.trace_id, "input_guard", "ok")
        try:
            adapter = interpreter if interpreter is not None else LangChainClaudeInterpreter()
            return LangGraphDialogueRunner(adapter).run(request)
        except BudgetExceeded:
            record(request.trace_id, "provider", "blocked", reason="local_session_budget")
            raise HTTPException(status_code=429, detail="local_session_budget") from None
        except (ValueError, ValidationError):
            logger.warning("Core dialogue output rejected; trace_id=%s", request.trace_id)
            raise HTTPException(status_code=502, detail="invalid_llm_output") from None
        except Exception as exc:
            # Do not print exception text/tracebacks: providers may echo private inputs.
            logger.error(
                "Core dialogue processing failed; trace_id=%s error_type=%s",
                request.trace_id, type(exc).__name__,
            )
            raise HTTPException(status_code=503, detail="llm_unavailable") from None
        finally:
            slots.release()

    return app


app = create_app()
