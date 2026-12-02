"""Deterministic condition identity, not semantic equivalence."""
from collections import Counter
import unicodedata

from app.schemas.dialogue import DialogueRequest, DialogueInterpretation

DUPLICATE_CONFIRMED_GUIDANCE = (
    "이미 같은 관심 조건이 있거나 변경안에 중복 조건이 있어요. "
    "기존 조건은 그대로예요. 추가하거나 수정할 조건을 알려주세요."
)


def condition_key(condition):
    text = " ".join(unicodedata.normalize("NFKC", condition.text).lower().split())
    return condition.scope, condition.polarity, condition.strength, text


def introduces_duplicate(request: DialogueRequest, result: DialogueInterpretation) -> bool:
    if result.decision != "propose":
        return False
    original = {c.condition_id: condition_key(c) for c in request.confirmed_preferences.conditions}
    before = Counter(original.values())
    after = before.copy()
    for change in result.proposed_changes:
        if change.operation in ("update", "remove"):
            after[original[change.target_condition_id]] -= 1
        if change.operation in ("add", "update"):
            after[condition_key(change.condition)] += 1
    # Existing legacy duplicates do not prevent unrelated edits or explicit removal.
    return any(count > max(1, before[key]) for key, count in after.items())
