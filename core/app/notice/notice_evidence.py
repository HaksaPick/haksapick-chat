"""Provider-only evidence IDs. The persisted domain and exact source guard stay unchanged."""
from typing import Annotated

from pydantic import Field

from app.schemas.notice import Deadline, GroundedFact, NoticeInterpretation

MAX_SPANS = 512
EvidenceId = Annotated[int, Field(strict=True, ge=1, le=MAX_SPANS)]


class ProviderFact(GroundedFact):
    evidence: tuple[EvidenceId, ...] = Field(min_length=1, max_length=3)


class ProviderDeadline(Deadline):
    evidence: tuple[EvidenceId, ...] = Field(default_factory=tuple, max_length=3)


class NoticeProviderInterpretation(NoticeInterpretation):
    """Tool schema, not a persisted NoticeInterpretation."""
    kind_evidence: tuple[EvidenceId, ...] = Field(default_factory=tuple, max_length=3)
    topics: tuple[ProviderFact, ...] = Field(default_factory=tuple, max_length=8)
    requirements: tuple[ProviderFact, ...] = Field(default_factory=tuple, max_length=8)
    actions: tuple[ProviderFact, ...] = Field(default_factory=tuple, max_length=6)
    deadline: ProviderDeadline


def _chunks(text):
    # Preserve exact contiguous source, overlap long lines to retain boundary facts.
    if len(text) <= 500:
        return [text]
    return [text[i:i + 500] for i in range(0, len(text), 420)]


def evidence_catalog(notice):
    # Prefer individual lines (important for complete requirement labels).
    # If a crawler produces hundreds of tiny lines, use overlapping contiguous
    # windows over the whole body rather than dropping later eligibility/deadlines.
    lines = [part for line in notice.content.splitlines()
             for part in _chunks(line) if part.strip()]
    if len(lines) > MAX_SPANS - 1:
        lines = [part for part in _chunks(notice.content) if part.strip()]
    out = []
    if notice.title:
        out.append({"id": 1, "field": "title", "quote": notice.title})
    for line in lines:
        out.append({"id": len(out) + 1, "field": "content", "quote": line})
    return out


def resolve_evidence_references(value, catalog):
    """Resolve only valid request-local IDs; legacy explicit quotes still undergo
    the original exact source validation. No fuzzy matches, guessed IDs or null-to-[].
    """
    if not isinstance(value, dict):
        return value, False
    by_id = {e["id"]: {"field": e["field"], "quote": e["quote"]} for e in catalog}
    normalized = False

    def resolve(items):
        nonlocal normalized
        if type(items) is int or (isinstance(items, dict) and set(items) == {"field", "quote"}):
            items = [items]
            normalized = True
        if not isinstance(items, (list, tuple)):
            return items  # domain schema rejects unsupported forms
        resolved = []
        seen = set()
        for item in items:
            if type(item) is int:
                if item not in by_id or item in seen:
                    raise ValueError("invalid_notice_evidence_reference")
                seen.add(item)
                resolved.append(by_id[item])
            elif isinstance(item, dict):
                # Old explicit-quote transport only; schema and exact substring
                # checks still reject invented quotes, invalid fields, extra keys.
                resolved.append(item)
            else:
                raise ValueError("invalid_notice_evidence_reference")
        return resolved

    def object_with_evidence(item):
        return ({**item, "evidence": resolve(item["evidence"])}
                if isinstance(item, dict) and "evidence" in item else item)

    out = dict(value)
    if "kind_evidence" in out:
        out["kind_evidence"] = resolve(out["kind_evidence"])
    for field in ("topics", "requirements", "actions"):
        if isinstance(out.get(field), (list, tuple)):
            out[field] = [object_with_evidence(item) for item in out[field]]
    if "deadline" in out:
        out["deadline"] = object_with_evidence(out["deadline"])
    return out, normalized
