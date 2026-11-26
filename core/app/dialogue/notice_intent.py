"""Narrow read-only intent route while actual notice lookup is not connected."""
import re
import unicodedata
from app.schemas.dialogue import DialogueInterpretation, DialogueRequest

LOOKUP_UNAVAILABLE = (
    "공지를 조회하려는 요청으로 이해했어요. 현재 채팅에는 실제 공지 조회가 "
    "아직 연결되지 않아 공지 목록을 가져올 수 없어요. 관심 조건은 변경하지 않았어요."
)
_CHANGE = re.compile(r"추가|포함|제외|삭제|수정|변경|지워|빼줘|빼 줘|설정|조건|받고 싶|받고싶|앞으로|계속|알림|알려주면|알려 주면")
_LOOKUP = re.compile(r"(?:가져\s*와|찾아|검색해|조회해|보여\s*줘|알려\s*줘)(?:\s*주세요|\s*줘|\s*줘요|요|주세요)?[.!?。！？~…]*$")
_SUBJECT = re.compile(r"공지|정보|소식|목록|현장실습|장학금|인턴|취업")


def route_notice_lookup(request: DialogueRequest) -> DialogueInterpretation | None:
    if request.notice_search_enabled:
        return None  # structured model planning for search, not the old unavailable route
    message = " ".join(unicodedata.normalize("NFKC", request.message).split())
    # Prefer existing clarification/explicit settings requests; never drop mixed intent.
    if request.unresolved_question or _CHANGE.search(message):
        return None
    if _SUBJECT.search(message) and _LOOKUP.search(message):
        return DialogueInterpretation(decision="no_change", assistant_message=LOOKUP_UNAVAILABLE)
    return None
