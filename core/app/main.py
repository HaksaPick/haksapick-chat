"""Internal Core HTTP boundary. Only an authenticated Backend should call this."""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timezone
from threading import BoundedSemaphore
from typing import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.dialogue.workflow import LangGraphDialogueRunner
from app.llm.adapter import DialogueInterpreter, LangChainClaudeInterpreter
from app.llm.budget import BudgetExceeded, DailyBudget, PINNED_MODEL
from app.notice.pipeline import RecommendationPipeline, build_claude_pipeline
from app.notice.rank_api import RankRequest, RankResponse, rank_page
from app.notice.batch_api import (RecommendationBatchRequest, RecommendationBatchResponse,
                                  prepare_batch, execute_batch)
from app.telemetry import configure_local_logging, record, traced_request
from app.schemas.dialogue import DialogueRequest, DialogueResponse
from app.security import InternalRequestBoundary, ContextLimit, provider_slots, serialize_context

logger = logging.getLogger("haksapick.api")


def create_app(interpreter: DialogueInterpreter | None = None, *,
               recommendation_factory: Callable[[], RecommendationPipeline] | None = None,
               clock: Callable[[], datetime] | None = None) -> FastAPI:
    app = FastAPI(title="HaksaPick B Core", version="0.1.0")

    app.add_middleware(InternalRequestBoundary)
    slots = provider_slots()
    rank_slots = BoundedSemaphore(2)
    now = clock or (lambda: datetime.now(timezone.utc))
    daily_budget = DailyBudget(now)

    def make_recommendation_pipeline(user_budget):
        if recommendation_factory is not None:
            return recommendation_factory()
        if os.getenv("HAKSAPICK_PAID_ENABLED") != "1" or os.getenv("HAKSAPICK_RECOMMENDATION_ENABLED") != "1":
            raise HTTPException(status_code=503, detail="recommendation_disabled")
        user_budget.parent.check_user(user_budget, max_output_tokens=8192)
        return build_claude_pipeline(budget=user_budget.parent, personal_budget=user_budget, cache_capacity=0)

    def user_budget(http):
        values = http.headers.getlist('X-HaksaPick-Budget-Owner')
        # Only the authenticated Backend sends this header. It never enters model context.
        if len(values) != 1 or not values[0] or len(values[0]) > 256:
            raise HTTPException(status_code=422, detail='budget_owner_required')
        return daily_budget.for_user(values[0])

    @app.get("/health")
    def health():
        # No keys, budgets, or user content in a public readiness response.
        if not os.getenv("HAKSAPICK_CORE_INTERNAL_TOKEN"):
            raise HTTPException(status_code=503, detail="internal_auth_not_configured")
        if os.getenv("HAKSAPICK_PAID_ENABLED") == "1":
            if not os.getenv("ANTHROPIC_API_KEY"):
                raise HTTPException(status_code=503, detail="provider_not_configured")
            try:
                daily_budget.current().snapshot()
            except Exception:
                raise HTTPException(status_code=503, detail="budget_not_ready") from None
        return {"status": "ok"}

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError):
        # Default validation errors can echo the offending input (including history).
        # Return only a stable error code, never values, field names or exception text.
        return JSONResponse(status_code=422, content={"detail": "invalid_request"})

    @app.post("/internal/haksapick/interpret", response_model=DialogueResponse)
    def interpret(request: DialogueRequest, http: Request) -> DialogueResponse:
        request = traced_request(request)
        started = time.monotonic()
        record(request.trace_id, "core_request", "received")
        try:
            serialize_context(request)
        except ContextLimit:
            record(request.trace_id, "input_guard", "blocked", reason="context_limit")
            raise HTTPException(status_code=413, detail="context_limit") from None
        if interpreter is None and os.getenv("HAKSAPICK_PAID_ENABLED") != "1":
            raise HTTPException(status_code=503, detail="paid_dialogue_disabled")
        if not slots.acquire(blocking=False):
            record(request.trace_id, "input_guard", "blocked", reason="capacity_limit")
            raise HTTPException(status_code=429, detail="core_capacity_limit")
        record(request.trace_id, "input_guard", "ok")
        try:
            adapter = interpreter if interpreter is not None else LangChainClaudeInterpreter(PINNED_MODEL,user_budget(http))
            response = LangGraphDialogueRunner(adapter).run(request)
            record(request.trace_id, "core_response", "ok", http_status=200,
                   duration_ms=round((time.monotonic() - started) * 1000))
            return response
        except BudgetExceeded as exc:
            reason = str(exc) if str(exc) in {"daily_call_limit", "daily_cost_limit", "user_daily_call_limit", "user_daily_cost_limit"} else "local_session_budget"
            budget = getattr(locals().get('adapter'), "budget", None)
            record(request.trace_id, "provider", "blocked", reason=reason,
                   **(budget.snapshot() if budget else {}))
            record(request.trace_id, "core_response", "error", http_status=429, reason=reason)
            raise HTTPException(status_code=429, detail=reason) from None
        except HTTPException:
            raise
        except (ValueError, ValidationError):
            record(request.trace_id, "core_response", "error", http_status=502, reason="invalid_llm_output",
                   duration_ms=round((time.monotonic() - started) * 1000))
            logger.warning("Core dialogue output rejected; trace_id=%s", request.trace_id)
            raise HTTPException(status_code=502, detail="invalid_llm_output") from None
        except Exception as exc:
            record(request.trace_id, "core_response", "error", http_status=503, error_type=type(exc).__name__,
                   duration_ms=round((time.monotonic() - started) * 1000))
            # Do not print exception text/tracebacks: providers may echo private inputs.
            logger.error(
                "Core dialogue processing failed; trace_id=%s error_type=%s",
                request.trace_id, type(exc).__name__,
            )
            raise HTTPException(status_code=503, detail="llm_unavailable") from None
        finally:
            slots.release()

    @app.post("/internal/haksapick/rank", response_model=RankResponse)
    def rank(request: RankRequest) -> RankResponse:
        if not rank_slots.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="rank_capacity_limit")
        try:
            serialize_context(request)
            return rank_page(request)
        except ContextLimit:
            raise HTTPException(status_code=413, detail="context_limit") from None
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid_notice_batch") from None
        finally:
            rank_slots.release()

    @app.post("/internal/haksapick/recommend", response_model=RecommendationBatchResponse)
    def recommend(request: RecommendationBatchRequest, http: Request) -> RecommendationBatchResponse:
        try:
            serialize_context(request)
            prepared = prepare_batch(request)
        except ContextLimit:
            raise HTTPException(status_code=413, detail="context_limit") from None
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid_notice_batch") from None
        if not slots.acquire(blocking=False):
            raise HTTPException(status_code=429, detail="core_capacity_limit")
        try:
            enabled = os.getenv('HAKSAPICK_PAID_ENABLED') == '1' and os.getenv('HAKSAPICK_RECOMMENDATION_ENABLED') == '1'
            pipeline = make_recommendation_pipeline(user_budget(http) if recommendation_factory is None and enabled else None)
            return execute_batch(request, prepared, pipeline, now=now())
        except BudgetExceeded as exc:
            reason = str(exc) if str(exc) in {'daily_call_limit','daily_cost_limit','user_daily_call_limit','user_daily_cost_limit'} else 'local_session_budget'
            raise HTTPException(status_code=429, detail=reason) from None
        except HTTPException:
            raise
        except Exception:
            # No raw provider errors or request content in logs or response.
            raise HTTPException(status_code=503, detail="recommendation_unavailable") from None
        finally:
            slots.release()

    return app


if os.getenv("HAKSAPICK_TRACE_ENABLED") == "1":
    configure_local_logging()

app = create_app()
