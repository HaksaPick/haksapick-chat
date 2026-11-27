"""Explicit loopback-only paid development mode. Never deploy this factory."""
from __future__ import annotations
import os
from app.dev_mock import LoopbackOnlyMiddleware
from app.llm.adapter import LangChainClaudeInterpreter, DirectClaudeInterpreter
from app.llm.budget import LocalBudget, PINNED_MODEL
from app.main import create_app
from app.notice.pipeline import build_claude_pipeline
from app.telemetry import configure_local_logging, record


def create_dev_claude_app():
    if os.getenv("HAKSAPICK_ENABLE_DEV_CLAUDE") != "1":
        raise RuntimeError("Development Claude requires explicit opt-in")
    if not os.getenv("ANTHROPIC_API_KEY") or not os.getenv("HAKSAPICK_CORE_INTERNAL_TOKEN"):
        raise RuntimeError("Development Claude requires server credentials")
    if os.getenv("HAKSAPICK_CLAUDE_MODEL") != PINNED_MODEL:
        raise RuntimeError("Development budget supports pinned Haiku 4.5 only")
    budget = LocalBudget.from_env()
    configure_local_logging()
    mode = os.getenv("HAKSAPICK_LOCAL_ADAPTER", "langchain")
    adapters = {"langchain": LangChainClaudeInterpreter, "sdk": DirectClaudeInterpreter}
    if mode not in adapters:
        raise ValueError("invalid_local_adapter")
    pilot = os.getenv("HAKSAPICK_ENABLE_DEV_RECOMMENDATION") == "1"
    if pilot and (os.getenv("CI") or budget.max_calls > 6 or budget.limit > 1_000_000):
        raise RuntimeError("Invalid local recommendation pilot limits")
    app = create_app(interpreter=adapters[mode](PINNED_MODEL, budget),
                     recommendation_factory=(lambda: build_claude_pipeline(budget=budget, cache_capacity=0)) if pilot else None)
    app.title = "HaksaPick B Core - LOCAL CLAUDE ONLY"
    app.add_middleware(LoopbackOnlyMiddleware)
    record("startup", "local_claude", "ok", adapter=mode, **budget.snapshot())
    return app
