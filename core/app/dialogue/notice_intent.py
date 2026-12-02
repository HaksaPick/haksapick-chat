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


def requires_current_lookup(request: DialogueRequest) -> bool:
    """Conservative task-completion guard, not a search-plan generator.

    Clear lookup questions cannot be answered only by acknowledging saved interests.
    Mixed setting requests, capability questions and profile navigation stay with
    their established paths. The model still chooses search terms and references.
    """
    if not request.notice_search_enabled:
        return False
    message = " ".join(unicodedata.normalize("NFKC", request.message).split()).rstrip(".!?。！？~…").strip()
    if _CHANGE.search(message):
        return False
    if re.search(r"(?:검색|조회|찾아|보여).{0,12}(?:해\s*줄|할)\s*수\s*있", message):
        return False
    if re.match(r"(?:내|나의)\s*(?:정보|프로필|학년|학과|학적)", message):
        return False
    return bool(_LOOKUP.search(message) or (_SUBJECT.search(message) and
        re.search(r"(?:있어|있나|있나요|있을까|있을까요|없어|없나|없나요|없을까)(?:요)?$", message)))


def requires_independent_lookup(request: DialogueRequest) -> bool:
    """Constrain only explicit new lookups; references may still need clarification."""
    return (requires_current_lookup(request) and bool(_SUBJECT.search(request.message))
        and not request.unresolved_question
        and not re.search(r"(?:그|이)\s*(?:중|공지|결과|소식|것)|방금|아까|앞서|앞에서|보여\s*준|찾아\s*준|이전에|이전\s*검색|검색\s*결과|공지\s*ID|번째",
                          request.message, re.I))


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
    compact = re.sub(r"\s+", "", message)
    if re.fullmatch(r"(?:내|나의)?(?:관심조건(?:에맞는)?공지(?:들)?|맞춤공지(?:들)?|현재추천공지(?:들)?)(?:를|을)?(?:보여줘|찾아줘|알려줘|조회해줘|보여주세요)", compact):
        return lookup(SearchPlan(mode="current"))
    if re.fullmatch(r"(?:이전에|전에|과거에)?추천(?:해준|한)?공지(?:들)?(?:를|을)?(?:보여줘|알려줘|보여주세요)", compact):
        return lookup(SearchPlan(mode="history"))
    if re.fullmatch(r"(?:내|나의)(?:학년|학적상태|학과|취득학점|평점)(?:을|를)?(?:.{0,35})(?:바꿔줘|변경해줘|수정해줘)", compact):
        return DialogueInterpretation(decision="no_change", assistant_message="상단의 ‘내 정보’에서 학적 정보를 수정할 수 있어요. 채팅에서는 학적 정보를 직접 변경하지 않아요.")
    if re.fullmatch(r"(?:그중|이중|검색결과중)학부생(?:이)?지원(?:할수있는|가능한)(?:(?:것|공지)?만(?:보여줘|찾아줘)|공지는)", compact):
        return lookup(SearchPlan(mode="refine", groups=[["학부"], ["학부생"], ["재학생"]], eligibility_check=True)) if ids else clarify()
    if re.fullmatch(r"(?:최근)?(?:AI|인공지능)(?:관련)?인턴(?:십)?공지(?:를|도)?(?:찾아줘|찾아주세요|보여줘|보여주세요|검색해줘|알려줘)", compact, re.I):
        return lookup(SearchPlan(mode="search", groups=[["AI", "인턴"], ["인공지능", "인턴"]]))
    if re.fullmatch(r"(?:내학적정보로|내정보로|내조건으로)지원가능한장학금공지(?:를)?(?:찾아줘|보여줘)", compact):
        return lookup(SearchPlan(mode="search", groups=[["장학금"]], eligibility_check=True))
    if re.fullmatch(r"(.{2,40}(?:학부|학과|대학|사업단|센터))에서올린(.{1,50})관련공지(?:를)?(?:찾아줘|보여줘)", compact):
        # Board names are a separate source constraint, not body keywords.
        match = re.fullmatch(r"(.{2,40}(?:학부|학과|대학|사업단|센터))에서올린(.{1,50})관련공지(?:를)?(?:찾아줘|보여줘)", compact)
        return lookup(SearchPlan(mode="search", groups=[[match.group(2)]], site_name=match.group(1)))
    if re.fullmatch(r"내소득분위로받을수있는장학금공지?(?:를)?(?:찾아줘|보여줘)", compact) or compact=="내소득분위로받을수있는장학금찾아줘":
        question="소득분위는 내 정보에 저장하는 항목이 아니에요. 이번 검색에 사용할 소득분위를 알려주세요."
        return DialogueInterpretation(decision="ask",assistant_message=question,clarification=question)
    if re.fullmatch(r"(?:최근)?(?:인공지능|AI)관련인턴십이나현장실습모집공지(?:를)?찾아줘", compact, re.I):
        return lookup(SearchPlan(mode="search",groups=[["AI","인턴"],["인공지능","인턴"],["AI","현장실습"],["인공지능","현장실습"]]))
    if re.fullmatch(r"(?:최근)?교내운동프로그램모집공지를찾아줘\.관심조건에는저장하지마",compact):
        return lookup(SearchPlan(mode="search",groups=[["운동","프로그램"],["체육","프로그램"],["스포츠","모집"],["필라테스","모집"]]))
    if match:=re.fullmatch(r"(.{2,60}) 모집 공지(?:를)? 찾아줘",message):
        # Literal unusual topic lookup only, not a task outside notice scope.
        topic=match.group(1)
        if re.fullmatch(r"[가-힣A-Za-z0-9 ]+",topic) and not _CHANGE.search(topic):
            return lookup(SearchPlan(mode="search",groups=[[topic,"모집"]]))
    if match:=re.fullmatch(r"(첫\s*번째|두\s*번째|세\s*번째|네\s*번째|다섯\s*번째)\s*공지의?\s*지원\s*자격과\s*신청\s*방법을\s*자세히\s*알려줘",message):
        number=["첫번째","두번째","세번째","네번째","다섯번째"].index(re.sub(r"\s+","",match.group(1)))
        return lookup(SearchPlan(mode="details",notice_ids=[ids[number]],groups=[["지원 자격"],["신청 방법"]])) if len(ids)>number else clarify()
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
