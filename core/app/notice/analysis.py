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


# Conservative contract: explicit date and optional adjacent 24-hour clock.
_DATE = re.compile(r"(?<!\d)(\d{4})\s*(?:년\s*|[./-]\s*)(\d{1,2})\s*(?:월\s*|[./-]\s*)(\d{1,2})\s*(?:일)?(?!\d)")

_CLOCK = re.compile(r"^[ \t]*\.?[ \t]*(?:\([월화수목금토일]\)[ \t]*)?(?:(\d{1,2})[ \t]*시(?:[ \t]*(\d{1,2})[ \t]*분)?|(\d{1,2}):(\d{2}))(?!\d)")
_AMBIGUOUS_CLOCK = re.compile(r"^[ \t]*\.?[ \t]*(?:\([월화수목금토일]\)[ \t]*)?(?:오전|오후|정오|자정|밤|새벽)")
# Korean particles may directly follow an ASCII timezone abbreviation (KST까지).
_ZONE = re.compile(r"(?i)(?<![A-Za-z])(?:KST|UTC|GMT|EST|PST|EDT|PDT|CET|JST)(?![A-Za-z])|한국\s*시간|현지\s*시간|[+-]\d{2}:\d{2}")


def adjacent_clock(text):
    if _AMBIGUOUS_CLOCK.match(text):
        raise NoticeAnalysisError("deadline_time_ambiguous")
    m = _CLOCK.match(text)
    if not m:
        return None
    h, minute = (m[1], m[2] or "0") if m[1] is not None else (m[3], m[4])
    if not 0 <= int(h) <= 23 or not 0 <= int(minute) <= 59:
        raise NoticeAnalysisError("invalid_source_time")
    rest = text[m.end():]
    if re.match(r"\s*(?:[:~–—-]|부터|\d+\s*분|\d+\s*초)", rest) or _ZONE.search(rest.split("\n", 1)[0]):
        raise NoticeAnalysisError("deadline_time_ambiguous")
    return f"{int(h):02d}:{int(minute):02d}"


def validate_deadline_clock(notice, deadline):
    raw = deadline.raw_text or ""
    match = _DATE.search(raw)
    if match is None:
        raise NoticeAnalysisError("deadline_date_not_supported")
    if _ZONE.search(raw):
        raise NoticeAnalysisError("deadline_time_ambiguous")
    if adjacent_clock(raw[match.end():]) != deadline.local_time:
        raise NoticeAnalysisError("deadline_time_not_supported")
    # Inspect the actual source, not just a possibly cropped quotation.
    clocks = []
    for evidence in deadline.evidence:
        if raw not in evidence.quote:
            continue
        source = notice.title if evidence.field == "title" else notice.content
        for occurrence in re.finditer(re.escape(evidence.quote), source or ""):
            for raw_occurrence in re.finditer(re.escape(raw), evidence.quote):
                start = occurrence.start() + raw_occurrence.start()
                tail = (source or "")[start + match.end():].split("\n", 1)[0]
                clocks.append(adjacent_clock(tail))
    if not clocks or any(clock != deadline.local_time for clock in clocks):
        raise NoticeAnalysisError("deadline_time_not_supported")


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
        validate_deadline_clock(notice, deadline)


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
