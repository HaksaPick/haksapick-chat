"""Bounded derived search aliases, separate from confirmed preferences."""
from __future__ import annotations

import unicodedata

from pydantic import Field, field_validator

from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeModel

DICTIONARY_REVISION = "academic-ko-v1"
MAX_ALIASES = 8
ALIAS_WEIGHT = 0.7

# Domain vocabulary, not notice IDs or case IDs. Related expressions, not
# logical equivalents: downstream recommendation must judge original intent.
GROUPS = (
    ("장학금", "장학생", "장학지원", "학비지원", "학비 감면"),
    ("취업", "채용", "공채", "구직", "입사", "면접", "이력서"),
    ("학부연구생", "연구실", "연구 경험", "연구활동", "실험실습", "연구역량"),
    ("대학원 진학", "학문후속세대", "연구자", "학부연구생"),
    ("교환학생", "해외 교류", "외국인 교류", "국제 교류", "해외 파견"),
    ("외국어", "어학", "언어 연수", "어학연수"),
    ("봉사활동", "교육봉사", "사회봉사", "자원봉사"),
    ("졸업", "학위 취득", "학위청구논문", "학위논문"),
    ("계절학기", "계절수업", "동기 계절학기", "하기 계절학기"),
    ("현장실습", "인턴십", "직무 체험", "실무 경험"),
    ("수강신청", "수강 신청", "교과목 신청"),
    ("휴학", "복학", "학적변동"),
    ("셔틀버스", "통학버스", "순환버스", "통학 차량"),
)


def normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


class QueryExpansion(NoticeModel):
    condition_id: str = Field(min_length=1, max_length=128)
    original_text: str = Field(min_length=1, max_length=300)
    aliases: tuple[str, ...] = Field(max_length=MAX_ALIASES)

    @field_validator("aliases")
    @classmethod
    def validate_aliases(cls, values):
        keys = [normalize(v) for v in values]
        if any(not key or len(v) > 80 or any(unicodedata.category(c).startswith("C") for c in v)
               for key, v in zip(keys, values)):
            raise ValueError("invalid_query_alias")
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate_query_alias")
        return values


def include_conditions(preferences):
    prefs = ConfirmedPreferences.model_validate(preferences)
    ids = [c.condition_id for c in prefs.conditions]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate_condition_id")
    if any(not c.text.strip() or not c.condition_id.strip() for c in prefs.conditions):
        raise ValueError("blank_candidate_condition")
    return tuple(c for c in prefs.conditions if c.scope == "notices" and c.polarity == "include")


def dictionary_expand(preferences) -> tuple[QueryExpansion, ...]:
    result = []
    for condition in include_conditions(preferences):
        original = normalize(condition.text)
        terms = {}
        # Match original text only, never recursively expand generated aliases.
        for group in GROUPS:
            if any(normalize(t) in original for t in group):
                for alias in group:
                    key = normalize(alias)
                    if key not in original and key not in terms:
                        terms[key] = alias
        result.append(QueryExpansion(condition_id=condition.condition_id,
                                     original_text=condition.text,
                                     aliases=tuple(terms.values())[:MAX_ALIASES]))
    return tuple(result)


def validate_expansions(conditions, expansions):
    if not isinstance(expansions, (tuple, list)) or len(expansions) > len(conditions):
        raise ValueError("invalid_query_expansions")
    allowed = {c.condition_id: c.text for c in conditions}
    result = {}
    for item in expansions:
        item = QueryExpansion.model_validate(item)
        if (item.condition_id not in allowed or item.condition_id in result
                or allowed[item.condition_id] != item.original_text):
            raise ValueError("stale_or_unknown_query_expansion")
        if any(normalize(t) == normalize(item.original_text) for t in item.aliases):
            raise ValueError("redundant_query_alias")
        result[item.condition_id] = item.aliases
    return result
