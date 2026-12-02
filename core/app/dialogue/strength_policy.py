"""Deterministic defaults and truthful pre-approval descriptions."""
from app.schemas.dialogue import ChangeOperation, ConditionDraft, DialogueInterpretation, DialogueRequest
from app.schemas.model_dialogue import ModelInterpretation
import re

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
            previous = existing.get(op.target_condition_id)
            name = " ".join(previous.text.split()) if previous else "선택한 관심 조건"
            explanations.append(f"‘{name[:100]}’ 조건을 삭제할까요?")
            continue
        draft = op.condition
        assert draft is not None
        previous = existing.get(op.target_condition_id)
        if op.operation == "update" and previous is None:
            raise ValueError("unknown update target")
        if draft.strength_intent != "unspecified":
            strength = draft.strength_intent
            reason = "요청하신 대로"
        elif previous is not None and previous.polarity == draft.polarity:
            strength = previous.strength
            reason = "기존 중요도를 유지해"
        else:
            strength = "preferred" if draft.polarity == "include" else "required"
            reason = "별도 요청이 없어 기본 설정인"
        # Explicit restriction must not silently become preferred. Only apply
        # to a single include operation in an unambiguous, single-clause request.
        msg=request.message.strip()
        if (len(value.proposed_changes)==1 and draft.polarity=="include"
                and not re.search(r"그리고|하지만|다만|제외|없애|제거|말고|해제|우선 추천|가급적",msg)
                and re.search(r"(?:반드시|무조건|꼭).{0,150}(?:것만|공지(?:만|를)|받고|알려|추천)",msg)
                and (request.pending_proposal is None or len(request.pending_proposal.operations)==1)):
            strength="required"
            reason="요청하신 대로"
        text=draft.text
        # A standalone broad topic is not shorthand for a prior internship/recruitment
        # topic. Apply only to a single model-authorized include add with no live draft.
        broad=re.fullmatch(r"(?:앞으로\s+)?([가-힣A-Za-z0-9 ]{1,60}?)\s*관련\s*공지(?:를|도)?\s*받고\s*싶(?:어|어요)[.!?]?",request.message.strip())
        if (broad and len(value.proposed_changes)==1 and request.pending_proposal is None
                and not request.unresolved_question and op.operation=="add"
                and draft.polarity=="include" and draft.strength_intent=="unspecified"
                and not re.search(r"그리고|기존|이전|그런|이런|같은|제외|필수|반드시",broad.group(1))):
            text=broad.group(1).strip()+" 관련 공지"
        condition = ConditionDraft(scope=draft.scope, polarity=draft.polarity,
                                   strength=strength, text=text)
        changes.append(ChangeOperation(operation=op.operation, target_condition_id=op.target_condition_id,
                                       condition=condition))
        label = LABELS[(condition.polarity, condition.strength)]
        # Bound the user-facing summary independently of the complete card text.
        name = " ".join(condition.text.split())
        name = name if len(name) <= 100 else name[:99] + "…"
        particle = "으로" if label == "우선 추천" else "로"
        explanations.append(f"‘{name}’은 {reason} ‘{label}’{particle} 제안해요.")
    message = "\n".join(explanations) + "\n변경안을 확인하고 승인하면 저장돼요."
    return DialogueInterpretation(decision="propose", assistant_message=message, proposed_changes=changes,
                                  search_plan=value.search_plan)
