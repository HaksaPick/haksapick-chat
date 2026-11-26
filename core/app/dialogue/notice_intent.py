"""Narrow deterministic read-only routes; general search remains model-planned."""
import re
import unicodedata
from app.schemas.dialogue import DialogueInterpretation, DialogueRequest, SearchPlan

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

# Full-message forms only: never turn a mixed setting request into a read-only one.
_REGIONS = "서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주|수원|천안|청주|전주|창원|성남|아산|공주"
_REFINE_REGION = re.compile(r"(?:그\s*중|이\s*중|그\s*결과\s*중|검색\s*결과\s*중)\s*("+_REGIONS+r")(?:\s*지역)?\s*(?:공지)?\s*만\s*(?:보여\s*줘|찾아\s*줘|알려\s*줘|보여\s*주세요)")
_DETAIL_ID = re.compile(r"공지\s*ID\s*([0-9]{1,19})\s*(?:의)?\s*(?:원문|내용)(?:을|를)?\s*(?:자세히\s*)?(?:보여\s*줘|보여\s*주세요|알려\s*줘|알려\s*주세요|조회해\s*줘)", re.I)
_DETAIL_SINGLE = re.compile(r"(?:이|그)\s*공지(?:의)?\s*(?:원문|내용)?(?:을|를)?\s*자세히\s*(?:보기|보여\s*줘|알려\s*줘|보여\s*주세요)")
_SIMPLE_SEARCH = re.compile(r"(?:최근\s*)?(장학금|국가장학금|현장실습|인턴|취업|공모전|교환학생|수강신청|학사일정)\s*공지(?:도|를)?\s*(?:찾아\s*줘|찾아\s*주세요|보여\s*줘|보여\s*주세요|검색해\s*줘|알려\s*줘)")

def route_grounded_search(request: DialogueRequest) -> DialogueInterpretation | None:
    if not request.notice_search_enabled:
        return None
    message = " ".join(unicodedata.normalize("NFKC", request.message).split()).rstrip(".!?。！？~…").strip()
    ids = request.recent_notice_ids
    def lookup(plan):
        return DialogueInterpretation(decision="no_change", assistant_message="공지 원문을 확인해 볼게요.", search_plan=plan)
    def clarify():
        question = "어떤 공지를 말씀하시는지 검색 결과에서 선택해 주세요."
        return DialogueInterpretation(decision="ask", assistant_message=question, clarification=question)
    if match := _DETAIL_ID.fullmatch(message):
        notice_id = match.group(1)
        return lookup(SearchPlan(mode="details", notice_ids=[notice_id])) if notice_id in ids and 0 < int(notice_id) <= 9223372036854775807 else clarify()
    if _DETAIL_SINGLE.fullmatch(message):
        return lookup(SearchPlan(mode="details", notice_ids=ids)) if len(ids) == 1 else clarify()
    if match := _REFINE_REGION.fullmatch(message):
        return lookup(SearchPlan(mode="refine", groups=[[match.group(1)]])) if ids else clarify()
    if match := _SIMPLE_SEARCH.fullmatch(message):
        return lookup(SearchPlan(mode="search", groups=[[match.group(1)]]))
    return None
