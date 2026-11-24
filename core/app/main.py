"""Internal Core HTTP boundary. Only an authenticated Backend should call this."""
from __future__ import annotations

import logging
import os
import secrets

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.dialogue.workflow import LangGraphDialogueRunner
from app.llm.adapter import DialogueInterpreter, LangChainClaudeInterpreter
from app.schemas.dialogue import DialogueRequest, DialogueResponse

logger = logging.getLogger("haksapick.api")


def create_app(interpreter: DialogueInterpreter | None = None) -> FastAPI:
    app = FastAPI(title="HaksaPick B Core", version="0.1.0")

    @app.middleware("http")
    async def authenticate_internal_request(request: Request, call_next):
        # Authenticate the internal POST before FastAPI parses/validates its body.
        if request.method == "POST" and request.url.path == "/internal/haksapick/interpret":
            expected = os.getenv("HAKSAPICK_CORE_INTERNAL_TOKEN")
            if not expected:
                return JSONResponse(status_code=503, content={"detail": "internal_auth_not_configured"})
            supplied = request.headers.get("X-HaksaPick-Internal-Token")
            if not supplied or not secrets.compare_digest(
                supplied.encode("utf-8"), expected.encode("utf-8")
            ):
                return JSONResponse(status_code=401, content={"detail": "unauthorized"})
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError):
        # Default validation errors can echo the offending input (including history).
        # Return only a stable error code, never values, field names or exception text.
        return JSONResponse(status_code=422, content={"detail": "invalid_request"})

    @app.post("/internal/haksapick/interpret", response_model=DialogueResponse)
    def interpret(request: DialogueRequest) -> DialogueResponse:
        try:
            adapter = interpreter if interpreter is not None else LangChainClaudeInterpreter()
            return LangGraphDialogueRunner(adapter).run(request)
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

    return app


app = create_app()
