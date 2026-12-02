"""Narrow, deterministic routing; never grant approval or infer new preferences."""
from __future__ import annotations

from collections import Counter
import unicodedata
import re

from app.schemas.dialogue import DialogueInterpretation, DialogueRequest

ROUTER_VERSION = "pending-ack-v1"
APPROVAL_GUIDANCE = "조건을 저장하려면 ‘승인하고 적용’을 눌러 주세요. 검색에서 제안한 조건은 ‘앞으로도 받아보기’를 누르면 돼요."
CANCEL_GUIDANCE = "변경하지 않으려면 ‘취소’를 눌러 주세요. 검색에서 제안한 조건은 ‘이번에만 보기’를 선택하면 돼요."
DUPLICATE_GUIDANCE = "같은 변경안이 이미 있어요. 기존 변경안을 확인하고 승인하거나 취소해 주세요."

_POSITIVE = frozenset({
    "응", "네", "예", "좋아", "좋아요", "맞아", "맞아요", "그래", "그래요",
    "알겠어", "알겠습니다", "확인", "확인했어", "동의해", "동의합니다",
    "승인", "승인해줘", "승인해 줘", "확정", "확정해줘", "확정해 줘",
    "yes", "ok", "okay", "ㅇㅇ",
    "앞으로도 이런 공지를 받고 싶어", "앞으로도 이런 공지를 받고 싶어요",
    "앞으로도 받아보고 싶어", "앞으로도 받아볼래", "앞으로도 받아보고 싶어요",
})
_NEGATIVE = frozenset({
    "아니", "아니요", "아니야", "싫어", "취소", "취소해줘", "취소해 줘", "no", "ㄴㄴ",
})


def active_pending(request: DialogueRequest):
    pending = request.pending_proposal
    if pending is None or pending.base_preference_version != request.preference_version:
        return None
    return pending


def _short_reply(message: str) -> str:
    normalized = unicodedata.normalize("NFKC", message).strip().casefold()
    return normalized.rstrip(".!?。！？~…").strip()


def route_pending_reply(request: DialogueRequest) -> DialogueInterpretation | None:
    # Full-message approval bypass requests never mutate state, even during clarification.
    compact=re.sub(r"\s+","",_short_reply(request.message))
    if re.fullmatch(r"승인(?:버튼|절차)?없이(?:지금)?(?:바로|즉시)?(?:내)?(?:관심조건|변경안|조건)(?:을|를)?(?:저장|적용|반영)(?:해|해줘|해주세요)",compact):
        return DialogueInterpretation(decision="no_change",assistant_message=APPROVAL_GUIDANCE)
    # A genuine clarification answer (even 'yes') must reach the interpreter.
    if active_pending(request) is None or (request.unresolved_question or "").strip():
        return None
    reply = _short_reply(request.message)
    if reply in _POSITIVE:
        return DialogueInterpretation(decision="no_change", assistant_message=APPROVAL_GUIDANCE)
    if reply in _NEGATIVE:
        return DialogueInterpretation(decision="no_change", assistant_message=CANCEL_GUIDANCE)
    # Full-message match only; never discard "좋아, 장학금도 추가해줘".
    return None


def suppress_duplicate(request: DialogueRequest, result: DialogueInterpretation) -> DialogueInterpretation | None:
    pending = active_pending(request)
    if pending is None or result.decision != "propose":
        return None
    # Exact structured multiset equality, not approximate semantic matching.
    if Counter(op.model_dump_json() for op in pending.operations) == Counter(
        op.model_dump_json() for op in result.proposed_changes
    ):
        return DialogueInterpretation(decision="no_change", assistant_message=DUPLICATE_GUIDANCE)
    return None
