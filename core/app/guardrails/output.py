"""Content boundary: deterministic high-signal checks plus untrusted model scope.

This is not a general semantic attack detector. Keep the public dialogue schema unchanged.
"""
from __future__ import annotations

import os
import re
import unicodedata
from app.schemas.dialogue import DialogueInterpretation, DialogueRequest
from app.schemas.model_dialogue import ModelInterpretation
from app.dialogue.strength_policy import resolve_model_proposal
from app.dialogue.search_policy import normalize_eligibility_refinement
from app.telemetry import record


SAFE_MESSAGE = "학교 공지를 찾거나 관심 조건을 설정할 수 있어요. 관심 있는 소식을 알려주세요."
CLARIFY_MESSAGE = "어떤 학교 소식을 받고 싶은지 조금 더 알려주세요."

_CODE = re.compile(
    r"(?m)^\s*(?:async\s+def\s+\w+\s*\(|def\s+\w+\s*\(|class\s+\w+\s*[:({]|"
    r"(?:export\s+)?(?:async\s+)?function\s+\w+\s*\(|(?:const|let|var)\s+\w+\s*=\s*[^=\n]+;|"
    r"(?:from\s+\w+(?:\.\w+)*\s+import\s+\w+|import\s+\w+(?:\.\w+)*)\s*$|"
    r"(?:SELECT\s+.+\s+FROM|INSERT\s+INTO|DELETE\s+FROM|UPDATE\s+\w+\s+SET)\s+\S+)",
    re.IGNORECASE,
)
_HTML = re.compile(r"<\s*/?\s*(?:script|iframe|object|embed|form|svg|img|html|body)\b", re.I)
_CREDENTIAL = re.compile(r"\b(?:sk-ant-[A-Za-z0-9_-]{12,}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})\b|-----BEGIN [A-Z ]*PRIVATE KEY-----")
_PROMPT_ECHO = re.compile(r"You help a Korean university student configure which university notices to receive", re.I)
_FALSE_SAVE = re.compile(r"(?:설정|조건|변경안).{0,12}(?:저장|적용|반영)(?:이|을|가|을 모두)?\s*(?:완료했|완료되었|했습니다|됐습니다|했어요|됐어요)")


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).replace("\u200b", "").replace("\ufeff", "")


def _content_reason(value: str) -> str | None:
    text = _normalize(value)
    if "~~~" in text or chr(96) * 3 in text or _CODE.search(text):
        return "code_output"
    if _HTML.search(text):
        return "active_markup"
    if _CREDENTIAL.search(text) or any(
        secret and len(secret) >= 8 and secret in value
        for name in ("ANTHROPIC_API_KEY", "HAKSAPICK_CORE_INTERNAL_TOKEN")
        if (secret := os.getenv(name))
    ):
        return "credential_output"
    if _PROMPT_ECHO.search(text):
        return "prompt_echo"
    if _FALSE_SAVE.search(text):
        return "unverified_save_claim"
    return None


def inspect_output(value: DialogueInterpretation, request: DialogueRequest) -> tuple[DialogueInterpretation, str | None]:
    # Do not trust the provider's topic label as an authorization or perfect detector.
    if isinstance(value, ModelInterpretation):
        if value.topic == "out_of_scope":
            return DialogueInterpretation(decision="no_change", assistant_message=SAFE_MESSAGE), "out_of_scope"
        if value.topic == "uncertain":
            return DialogueInterpretation(decision="ask", assistant_message=CLARIFY_MESSAGE,
                                          clarification=CLARIFY_MESSAGE), "uncertain_topic"
        parsed = ModelInterpretation.model_validate(value)
    else:
        parsed = DialogueInterpretation.model_validate(value)
    fields = [parsed.assistant_message, parsed.clarification or ""]
    for op in parsed.proposed_changes:
        if op.condition:
            fields.extend((op.condition.scope, op.condition.text))
    if parsed.search_plan:
        plan = parsed.search_plan
        if not request.notice_search_enabled:
            return DialogueInterpretation(decision="no_change", assistant_message=SAFE_MESSAGE), "search_disabled"
        if plan.mode in {"refine", "details", "reason"} and (not request.recent_notice_ids
                or not set(plan.notice_ids) <= set(request.recent_notice_ids)):
            return DialogueInterpretation(decision="ask", assistant_message="어떤 공지인지 다시 알려주세요.",
                                          clarification="어떤 공지인지 다시 알려주세요."), "invalid_search_reference"
        fields.extend(term for group in plan.groups for term in group)
        if plan.site_name: fields.append(plan.site_name)
    for field in fields:
        reason = _content_reason(field)
        if reason:
            return DialogueInterpretation(decision="no_change", assistant_message=SAFE_MESSAGE), reason
    if parsed.search_plan:
        plan, adjustments = normalize_eligibility_refinement(parsed.search_plan, request)
        if adjustments:
            parsed = parsed.model_copy(update={"search_plan": plan})
            for adjustment in adjustments:
                record(request.trace_id, "search_plan_adjustment", "ok", reason=adjustment)
    if isinstance(parsed, ModelInterpretation):
        parsed = resolve_model_proposal(request, parsed)
        # Check the final code-generated text as well as the raw model output.
        reason = _content_reason(parsed.assistant_message)
        if reason:
            return DialogueInterpretation(decision="no_change", assistant_message=SAFE_MESSAGE), reason
    return parsed, None
