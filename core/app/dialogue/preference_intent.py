"""Conservative, full-message preference routes. Never approve or write settings."""
import re
from app.schemas.dialogue import ChangeOperation, ConditionDraft, DialogueInterpretation, DialogueRequest
from app.dialogue.state_router import active_pending

def compact(text):
    return re.sub(r"\s+","",text).strip(".!?。！？")

def ask(text):
    return DialogueInterpretation(decision="ask",assistant_message=text,clarification=text)

def route_explicit_preference(request: DialogueRequest):
    message=compact(request.message)
    pending=active_pending(request)
    # A broad request is not equivalent to a narrower saved eligibility restriction.
    if pending is None and not request.unresolved_question and re.fullmatch(
        r"(?:앞으로)?(?:AI|인공지능)(?:관련)?인턴(?:십)?(?:모집)?공지(?:도|를)?받고싶(?:어|어요)",message,re.I):
        candidates=[c for c in request.confirmed_preferences.conditions if c.polarity=="include"
                    and re.search(r"AI|인공지능|LLM",c.text,re.I) and "인턴" in c.text
                    and re.search(r"지원할수있는|지원가능|대상|한정|제한",compact(c.text))]
        if len(candidates)==1:
            return ask("기존 AI 인턴 관심 조건에는 지원 대상 제한이 있어요. 그 제한을 유지할까요, 아니면 지원 대상 제한 없이 범위를 넓힐까요?")
    # Only an explicitly named topic and a single matching pending add/update.
    # Other operations stay exactly as they were; ambiguous targets go to the model.
    if pending is None:
        return None
    match=re.fullmatch(r"([가-힣A-Za-z0-9 ]{2,35}?)(?:공지|조건)(?:는|은|을|를)\s*(.{2,100}?)\s*위주로\s*바꿔\s*줘[.!?]?",request.message.strip())
    if not match:
        return None
    topic=compact(match.group(1))
    detail=match.group(2).strip()
    if not topic or not re.fullmatch(r"[가-힣A-Za-z0-9 ]{2,100}",detail) or topic not in compact(detail):
        return None
    if re.search(r"그리고|또한|제외|삭제|취소|필수|반드시|우선추천",compact(detail)):
        return None
    targets=[i for i,op in enumerate(pending.operations) if op.condition is not None
             and op.condition.polarity=="include" and topic in compact(op.condition.text)]
    if len(targets)!=1:
        return None
    # If an independently confirmed matching condition exists, do not guess which one.
    index=targets[0]
    old=pending.operations[index]
    if any(topic in compact(c.text) and c.condition_id!=old.target_condition_id
           for c in request.confirmed_preferences.conditions):
        return None
    suffix=" 신청 공지" if "신청" in old.condition.text and "신청" not in detail else (" 공지" if "공지" not in detail else "")
    replacement=ConditionDraft(scope=old.condition.scope,polarity=old.condition.polarity,
                               strength=old.condition.strength,text=detail+suffix)
    operations=list(pending.operations)
    operations[index]=ChangeOperation(operation=old.operation,target_condition_id=old.target_condition_id,condition=replacement)
    return DialogueInterpretation(decision="propose",
        assistant_message=f"검토 중인 조건을 ‘{replacement.text}’으로 수정했어요. 변경안을 확인하고 승인하면 저장돼요.",
        proposed_changes=operations)
