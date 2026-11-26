"""Deterministic defaults and truthful pre-approval descriptions."""
from app.schemas.dialogue import ChangeOperation, ConditionDraft, DialogueInterpretation, DialogueRequest
from app.schemas.model_dialogue import ModelInterpretation

POLICY_VERSION = "strength-defaults-v1"

LABELS = {
    ("include", "preferred"): "우선 추천",
    ("include", "required"): "꼭 알려주기",
    ("exclude", "preferred"): "가급적 제외",
    ("exclude", "required"): "추천 제외",
}


def resolve_model_proposal(request: DialogueRequest, value: ModelInterpretation) -> DialogueInterpretation:
    if value.decision != "propose":
        return DialogueInterpretation.model_validate(value.model_dump(exclude={"topic"}))
    existing = {c.condition_id: c for c in request.confirmed_preferences.conditions}
    changes = []
    explanations = []
    for op in value.proposed_changes:
        if op.operation == "remove":
            changes.append(ChangeOperation(operation="remove", target_condition_id=op.target_condition_id))
            explanations.append("지정하신 기존 조건의 삭제를 제안해요.")
            continue
        draft = op.condition
        assert draft is not None
        previous = existing.get(op.target_condition_id)
        if op.operation == "update" and previous is None:
            raise ValueError("unknown update target")
        if draft.strength_intent != "unspecified":
            strength = draft.strength_intent
            reason = "말씀하신 요청에 따라"
        elif previous is not None and previous.polarity == draft.polarity:
            strength = previous.strength
            reason = "중요도를 따로 바꾸지 않으셔서 기존 설정대로"
        else:
            strength = "preferred" if draft.polarity == "include" else "required"
            reason = "중요도를 따로 말씀하지 않으셔서 기본 설정인"
        condition = ConditionDraft(scope=draft.scope, polarity=draft.polarity,
                                   strength=strength, text=draft.text)
        changes.append(ChangeOperation(operation=op.operation, target_condition_id=op.target_condition_id,
                                       condition=condition))
        label = LABELS[(condition.polarity, condition.strength)]
        # Bound the user-facing summary independently of the complete card text.
        name = " ".join(condition.text.split())
        name = name if len(name) <= 100 else name[:99] + "…"
        particle = "으로" if label == "우선 추천" else "로"
        explanations.append(f"‘{name}’은 {reason} ‘{label}’{particle} 설정할게요.")
    message = "\n".join(explanations) + "\n변경안을 확인하고 승인하면 적용돼요."
    return DialogueInterpretation(decision="propose", assistant_message=message, proposed_changes=changes,
                                  search_plan=value.search_plan)
