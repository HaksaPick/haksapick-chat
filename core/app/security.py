"""Deterministic input and provider-capacity limits; no prompt keyword blacklist."""
from __future__ import annotations

import json
import os
import secrets
from threading import BoundedSemaphore

from starlette.responses import JSONResponse

MAX_BODY_BYTES = 256 * 1024
MAX_CONTEXT_BYTES = 128 * 1024
MAX_CONCURRENT = 4
PATH = "/internal/haksapick/interpret"
RECOMMEND_PATH = "/internal/haksapick/recommend"
RANK_PATH = "/internal/haksapick/rank"
PROTECTED_PATHS = frozenset({PATH, RECOMMEND_PATH, RANK_PATH})


class ContextLimit(ValueError):
    pass


def serialize_context(request) -> str:
    # Never silently truncate confirmed exclusions or other authoritative state.
    context = json.dumps(request.model_dump(mode="json", exclude={"academic_profile"} if getattr(request,"academic_profile",None) is None else None), ensure_ascii=False, separators=(",", ":"))
    if len(context.encode("utf-8")) > MAX_CONTEXT_BYTES:
        raise ContextLimit("context_limit")
    return context


def provider_slots():
    return BoundedSemaphore(MAX_CONCURRENT)


class InternalRequestBoundary:
    """Authenticate and cap bytes before parsing, including chunked bodies."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in PROTECTED_PATHS:
            return await self.app(scope, receive, send)

        async def reject(status, detail):
            await JSONResponse(status_code=status, content={"detail": detail})(scope, receive, send)

        expected = os.getenv("HAKSAPICK_CORE_INTERNAL_TOKEN")
        if not expected:
            return await reject(503, "internal_auth_not_configured")
        headers = scope.get("headers", [])
        supplied = [value for name, value in headers if name.lower() == b"x-haksapick-internal-token"]
        if len(supplied) != 1 or not secrets.compare_digest(supplied[0], expected.encode("utf-8")):
            return await reject(401, "unauthorized")
        lengths = [value for name, value in headers if name.lower() == b"content-length"]
        if lengths:
            try:
                size = int(lengths[0])
                if len(lengths) != 1 or size < 0:
                    raise ValueError()
            except ValueError:
                return await reject(400, "invalid_request")
            if size > MAX_BODY_BYTES:
                return await reject(413, "request_too_large")

        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            chunk = event.get("body", b"")
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                return await reject(413, "request_too_large")
            body.extend(chunk)
            if not event.get("more_body", False):
                break

        replayed = False
        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()
        await self.app(scope, replay, send)
