"""Narrow deterministic eligibility checks, not a general Korean rule parser."""
import re

from app.schemas.recommendation import RecommendationJudgment

# Server-owned deployment context, not a claim inferred from a notice or user text.
# This service's academic profile is explicitly scoped to Chungnam National University.
INSTITUTION_CONTEXT = {
    "university": "충남대학교",
    "region": "대전·충청권",
    "profile_scope": "충남대학교 학적 정보 (사용자 입력, 별도 학적 인증 아님)",
}

ADJUSTMENTS = frozenset({"singleton_condition_array", "explicit_or_eligibility",
                         "gpa_scale_unverified", "reused_relevance_evidence", "explicit_regional_student_eligibility",
                         "impossible_condition_conflict", "relevance_from_matched_include"})


_REGION_TARGET = r"대전[ㆍ·]충청권 소재 대학교 대학생\(재학생, 휴학생\)"
# Only the complete supported volunteer announcement layout may be reconciled.
# An additional line, altered clause, extra requirement, or unknown profile remains
# with the semantic interpreter. Do not treat a partial regex hit as eligibility.
_VOLUNTEER_LAYOUT = re.compile(
    r"(?:1\. 관련: 대전광역시교육청 혁신정책과-\d+\(\d{4}\.\d{1,2}\.\d{1,2}\.\)\n2\. )?"
    r"대전광역시에서 운영하는 교육기부 공동체인「대전교육서포터즈단」에서 대학생 재능기부\(봉사활동\) 사업을 추진"
    r"(?:하여 안내드립니다|하니, 관심있는 학생들의 참여 바랍니다|합니다)\.\n"
    r"(?:가|1)\. 모집대상: (" + _REGION_TARGET + r")\n"
    r"(?:나|2)\. 활동기간: \d{4}\. \d{1,2}\.~ \d{1,2}월말까지\(학교 겨울방학 중\)\n"
    r"(?:다|3)\. 활동분야: 캠프, 학습지도, 도서관, 행정, 교무, 보건, 급식지원 업무 등\n"
    r"(?:라|4)\. 신청방법: \d{4}\. \d{1,2}\. \d{1,2}\.\([월화수목금토일]\)까지 "
    r"이메일\([A-Za-z0-9._%+-]+@korea\.kr\) 직접 신청\(붙임1 참고\)"
    r"(?:\n붙임 1\. \d{4}학년도 겨울방학 대학생 재능기부\(봉사활동\) 안내문 1부\."
    r"\n2\. \d{4}학년도 겨울방학 대학생 재능기부\(봉사활동\) 신청 대상학교 현황 1부\.)?"
)
_VOLUNTEER_TITLE = re.compile(
    r"(?:\[(?:기타|공지|안내)\]\s*)?대전교육서포터즈단 대학생\(겨울방학\) 재능기부\(봉사활동\) 희망자 모집 안내"
)


def _regional_student_eligibility(request, judgment, evidence):
    # CNU enrollment is explicitly scoped by the service, not by the notice URL.
    # Do not override a definite model finding or infer a missing student status.
    if judgment.eligibility != "unknown" or len(request.analysis.interpretation.requirements) != 1:
        return None
    status = request.academic_profile.enrollment_status
    if status not in {"enrolled", "on_leave", "graduated"}:
        return None
    body = request.notice.content.strip()
    simple = re.fullmatch(
        r"(?:지원 대상|지원자격|모집대상): (" + _REGION_TARGET + r")\n"
        r"신청 마감: \d{4}년 \d{1,2}월 \d{1,2}일", body)
    if simple and re.fullmatch(r"[가-힣A-Za-z ]{1,60} 모집", request.notice.title or ""):
        match = simple
    elif _VOLUNTEER_TITLE.fullmatch(request.notice.title or ""):
        match = _VOLUNTEER_LAYOUT.fullmatch(body)
    else:
        return None
    if match is None:
        return None
    target = match[1]
    anchor = next((e for e in evidence if e.quote == target or
                   e.quote in {label + target for label in
                               ("지원 대상: ", "지원자격: ", "모집대상: ", "가. 모집대상: ", "1. 모집대상: ")}), None)
    if anchor is None:
        return None
    raw = judgment.model_dump()
    raw.update(eligibility="met_stated_requirements" if status in {"enrolled", "on_leave"} else "unmet",
               eligibility_reason="충남대학교 학적과 원문에 명시된 대전·충청권 대학 재학·휴학 요건 비교",
               eligibility_evidence=[anchor], profile_fields=["enrollment_status"])
    return RecommendationJudgment.model_validate(raw)


def reconcile_eligibility(request, judgment):
    """Called only after full original model output validation.

    Never infer absent facts or turn an unsupported expression into a definite result.
    Positive OR override requires an exact complete supported body layout.
    GPA missing/incompatible scale can conservatively downgrade a definite decision.
    """
    analysis = request.analysis.interpretation
    profile = request.academic_profile
    if analysis.eligibility_kind != "stated":
        return judgment, None
    evidence = [e for fact in analysis.requirements for e in fact.evidence if e.field == "content"]
    regional = _regional_student_eligibility(request, judgment, evidence)
    if regional is not None:
        return regional, "explicit_regional_student_eligibility"
    # Scale must be explicit in a grounded requirement. No conversion is assumed.
    for e in evidence:
        m = re.search(r"평점\s*\d+(?:\.\d+)?\s*이상\s*\(\s*(\d+(?:\.\d+)?)\s*만점\s*\)", e.quote)
        if (m and judgment.eligibility in {"met_stated_requirements", "unmet"}
                and (profile.previous_term_gpa is None or profile.gpa_scale != float(m[1]))):
            fields = [f for f in ("previous_term_gpa", "gpa_scale") if getattr(profile, f) is not None]
            raw = judgment.model_dump()
            raw.update(eligibility="unknown", eligibility_reason="평점 또는 동일 척도 확인 필요",
                       eligibility_evidence=[e], profile_fields=fields)
            return RecommendationJudgment.model_validate(raw), "gpa_scale_unverified"
    # The narrow supported grammar accepts one labeled requirement and one date-only
    # deadline, and no additional body lines. Extra qualifications/negation/clauses
    # remain with the semantic interpreter; never override based on a partial match.
    lines = [line.strip() for line in request.notice.content.splitlines() if line.strip()]
    if len(lines) != 2 or not re.fullmatch(r"신청 마감:\s*\d{4}년\s*\d{1,2}월\s*\d{1,2}일", lines[1]):
        return judgment, None
    m = re.fullmatch(r"지원 대상:\s*((\d{1,2})학년 이상 또는 (\d{1,3})학점 이상 이수한 재학생)", lines[0])
    if not m or len(analysis.requirements) != 1:
        return judgment, None
    anchor = next((e for e in evidence if e.quote in {m[1], lines[0]}), None)
    if anchor is None:
        return judgment, None
    # Reconcile only where title also contains no extra qualifications.
    if not re.fullmatch(r"[가-힣A-Za-z ]{1,60} 모집", request.notice.title or ""):
        return judgment, None
    y = None if profile.year is None else profile.year >= int(m[2])
    c = None if profile.completed_credits is None else profile.completed_credits >= int(m[3])
    enrolled = {"enrolled": True, "on_leave": False, "graduated": False}.get(profile.enrollment_status)
    alternative = True if True in (y, c) else False if y is False and c is False else None
    met = False if enrolled is False or alternative is False else True if enrolled is True and alternative is True else None
    status = "unknown" if met is None else "met_stated_requirements" if met else "unmet"
    if status == judgment.eligibility:
        return judgment, None
    fields = [f for f in ("year", "completed_credits", "enrollment_status") if getattr(profile, f) is not None]
    raw = judgment.model_dump()
    raw.update(eligibility=status, eligibility_reason="학년 또는 이수학점 중 하나와 재학 조건을 코드로 비교",
               eligibility_evidence=[anchor], profile_fields=fields)
    return RecommendationJudgment.model_validate(raw), "explicit_or_eligibility"
