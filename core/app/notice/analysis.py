"""Read-only interpretation boundary. No DB, HTTP, or approval capability."""
import hashlib
import json
import re
from datetime import date
from typing import Protocol

from pydantic import ValidationError

from app.schemas.notice import NoticeAnalysis, NoticeInput, NoticeInterpretation


class NoticeAnalysisError(ValueError):
    """Safe error code, not raw model/notice contents."""


class NoticeInterpreter(Protocol):
    def interpret(self, notice: NoticeInput) -> NoticeInterpretation: ...


# Conservative first contract: explicit year/month/day, date-only. No invented year.
_DATE = re.compile(r"(?<!\d)(\d{4})\s*(?:년\s*|[./-]\s*)(\d{1,2})\s*(?:월\s*|[./-]\s*)(\d{1,2})\s*(?:일)?(?!\d)")


def content_digest(notice: NoticeInput) -> str:
    payload = json.dumps([notice.title, notice.content, notice.source_url],
                         ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_interpretation(notice: NoticeInput, result: NoticeInterpretation) -> None:
    if notice.notice_id != result.notice_id:
        raise NoticeAnalysisError("notice_id_mismatch")
    evidence = list(result.kind_evidence) + list(result.deadline.evidence)
    for fact in (*result.topics, *result.requirements, *result.actions):
        evidence.extend(fact.evidence)
    for item in evidence:
        source = notice.title if item.field == "title" else notice.content
        if not source or item.quote not in source:
            raise NoticeAnalysisError("evidence_not_in_source")
    deadline = result.deadline
    if deadline.raw_text is not None and not any(deadline.raw_text in e.quote for e in deadline.evidence):
        raise NoticeAnalysisError("deadline_text_not_in_evidence")
    if deadline.kind == "specified":
        # Require the full date inside the actual quoted deadline text. Publication date
        # and other unrelated quotes cannot supply a missing year. Role/meaning is still
        # a semantic evaluation concern, not something exact quote matching proves.
        dates = set()
        for y, m, d in _DATE.findall(deadline.raw_text or ""):
            try:
                dates.add(date(int(y), int(m), int(d)))
            except ValueError:
                raise NoticeAnalysisError("invalid_source_date") from None
        if dates != {deadline.date}:
            raise NoticeAnalysisError("deadline_date_not_supported")


def analyze_notice(notice: NoticeInput, interpreter: NoticeInterpreter) -> NoticeAnalysis:
    try:
        notice = NoticeInput.model_validate(notice)
    except ValidationError:
        raise NoticeAnalysisError("invalid_notice") from None
    if len(notice.model_dump_json().encode("utf-8")) > 128 * 1024:
        raise NoticeAnalysisError("notice_context_limit")
    try:
        raw = interpreter.interpret(notice)
        result = NoticeInterpretation.model_validate(raw)
    except ValidationError:
        raise NoticeAnalysisError("invalid_analysis") from None
    except Exception:
        raise NoticeAnalysisError("interpreter_failed") from None
    validate_interpretation(notice, result)
    digest = content_digest(notice)
    return NoticeAnalysis(notice_id=notice.notice_id, notice_version=notice.version or "sha256:" + digest,
                          content_sha256=digest, source_url=notice.source_url,
                          published_at=notice.published_at, interpretation=result)
