"""Local metadata-only tracing. No payload, user ID, token, or external tracing."""
from __future__ import annotations
import json
import logging
import sys
from uuid import uuid4

logger = logging.getLogger("haksapick.trace")


def configure_local_logging():
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("[Core] %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def record(trace_id, stage, status, **metadata):
    logger.info(json.dumps({"trace_id": trace_id, "stage": stage, "status": status, **metadata},
                           ensure_ascii=False))


def traced_request(request):
    if request.trace_id:
        return request
    return request.model_copy(update={"trace_id": uuid4().hex})
