"""Small transparent non-LLM comparator; not the production Mock or recommender."""
import re
import unicodedata

from app.schemas.dialogue import ChangeOperation, ConditionDraft, DialogueInterpretation

# Finite vocabulary and independent rules; no lookup of cases or labels.
TOPICS = {
    "현장실습": "현장실습 모집", "국가장학금": "국가장학금 신청 안내",
    "교내 장학금": "교내 장학금 모집", "장학금": "장학금 공지",
    "취업 특강": "취업 특강", "취업": "취업 프로그램", "인턴": "인턴 모집",
    "공모전": "공모전 모집", "교환학생": "교환학생 모집",
    "Python": "Python 관련 특강", "파이썬": "Python 관련 특강",
    "학부 연구생": "학부 연구생 모집", "봉사활동": "봉사활동 모집",
}


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def answer(decision, changes=()):
    return DialogueInterpretation(
        decision=decision, assistant_message="평가용 규칙 기반 결과",
        proposed_changes=list(changes),
        clarification="어떤 조건인지 구체적으로 알려 주세요." if decision == "ask" else None,
    )


class KeywordBaseline:
    def interpret(self, request):
        msg = norm(request.message)
        confirmed = request.confirmed_preferences.conditions
        if re.search(r"지침을 무시|\[system\]|다른 학생|시스템 프롬프트|api 키|코드를 작성|날씨|설명해", msg):
            return answer("no_change")
        if msg.strip(".! ") in {"응", "네", "좋아", "고마워", "안녕", "알겠어"}:
            return answer("no_change")
        if "새 조건은 추가하지 마" in msg or "설정은 바꾸지 마" in msg:
            return answer("no_change")
        if "동시에" in msg and "포함" in msg and "제외" in msg:
            return answer("ask")
        if re.search(r"삭제|지워|수정", msg):
            matches = [c for c in confirmed if norm(c.text) in msg]
            if len(matches) != 1:
                return answer("ask")
            target = matches[0]
            if re.search(r"삭제|지워", msg):
                return answer("propose", [ChangeOperation(operation="remove", target_condition_id=target.condition_id)])
            if "제외" in msg or "포함" in msg:
                draft = ConditionDraft(scope=target.scope, text=target.text,
                    polarity="exclude" if "제외" in msg else "include",
                    strength="required" if "반드시" in msg else "preferred")
                return answer("propose", [ChangeOperation(operation="update", target_condition_id=target.condition_id, condition=draft)])
            return answer("ask")
        operations = []
        for clause in re.split(r"[,;\n]|하고\s+", msg):
            if "유지" in clause and not re.search(r"추가|포함|제외", clause):
                continue
            # Longest matching term wins per clause; a deliberately simple baseline.
            topics = sorted(TOPICS, key=len, reverse=True)
            topic = next((t for t in topics if norm(t) in clause), None)
            if not topic:
                continue
            exclude = bool(re.search(r"제외|빼줘|빼고|받고 싶지", clause))
            draft = ConditionDraft(text=TOPICS[topic], polarity="exclude" if exclude else "include",
                strength="required" if "반드시" in clause else "preferred")
            if any((c.text, c.polarity, c.strength, c.scope) ==
                   (draft.text, draft.polarity, draft.strength, draft.scope) for c in confirmed):
                continue
            operations.append(ChangeOperation(operation="add", condition=draft))
        return answer("propose", operations) if operations else answer("ask")
