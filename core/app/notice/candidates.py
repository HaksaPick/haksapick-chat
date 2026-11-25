"""Read-only lexical candidate ranking; a miss is not an exclusion."""
from dataclasses import dataclass
import unicodedata

from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeInput

MAX_CANDIDATES = 100


@dataclass(frozen=True)
class RankedCandidate:
    notice: NoticeInput
    include_matches: tuple[str, ...]
    exclude_matches: tuple[str, ...]


def _normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def rank_candidates(notices: list[NoticeInput] | tuple[NoticeInput, ...],
                    preferences: ConfirmedPreferences) -> tuple[RankedCandidate, ...]:
    if len(notices) > MAX_CANDIDATES:
        raise ValueError("candidate_batch_limit")
    preferences = ConfirmedPreferences.model_validate(preferences)
    ids = [c.condition_id for c in preferences.conditions]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate_condition_id")
    conditions = [(c, _normalize(c.text)) for c in preferences.conditions
                  if c.scope == "notices"]
    if any(not term for _, term in conditions):
        raise ValueError("blank_candidate_condition")
    ranked = []
    seen = set()
    for raw in notices:
        notice = NoticeInput.model_validate(raw)
        if notice.notice_id in seen:
            raise ValueError("duplicate_notice_id")
        seen.add(notice.notice_id)
        source = (_normalize(notice.title or ""), _normalize(notice.content))
        included, excluded = [], []
        for condition, term in conditions:
            if any(term in field for field in source):
                (included if condition.polarity == "include" else excluded).append(
                    condition.condition_id)
        ranked.append(RankedCandidate(notice, tuple(included), tuple(excluded)))
    return tuple(sorted(ranked, key=lambda c: -len(c.include_matches)))
