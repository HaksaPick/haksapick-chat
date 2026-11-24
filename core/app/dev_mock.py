"""Opt-in, loopback-only development entry point.

Run ONLY locally:
    HAKSAPICK_ENABLE_DEV_MOCK=1 HAKSAPICK_CORE_INTERNAL_TOKEN=... \
      poetry run uvicorn app.dev_mock:create_dev_app --factory --host 127.0.0.1

Never deploy this entry point. Production continues to use app.main:app.
"""
from __future__ import annotations

import os

from fastapi import FastAPI
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.llm.local_demo import LocalDemoInterpreter
from app.main import create_app
from app.telemetry import configure_local_logging


class LoopbackOnlyMiddleware(BaseHTTPMiddleware):
    """Reject remote socket clients, even if someone binds the demo to 0.0.0.0."""

    async def dispatch(self, request, call_next):
        client = request.client.host if request.client else None
        if client not in {"127.0.0.1", "::1"}:
            return JSONResponse({"detail": "dev_mock_loopback_only"}, status_code=403)
        return await call_next(request)


def create_dev_app() -> FastAPI:
    if os.getenv("HAKSAPICK_ENABLE_DEV_MOCK") != "1":
        raise RuntimeError("Development Mock requires HAKSAPICK_ENABLE_DEV_MOCK=1")
    if not os.getenv("HAKSAPICK_CORE_INTERNAL_TOKEN"):
        raise RuntimeError("Development Mock requires HAKSAPICK_CORE_INTERNAL_TOKEN")
    configure_local_logging()
    app = create_app(interpreter=LocalDemoInterpreter())
    app.title = "HaksaPick B Core - LOCAL MOCK ONLY"
    app.add_middleware(LoopbackOnlyMiddleware)
    return app
