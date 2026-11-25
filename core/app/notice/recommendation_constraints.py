"""Narrow deterministic eligibility checks, not a general Korean rule parser."""
import re

from app.schemas.recommendation import RecommendationJudgment

ADJUSTMENTS = frozenset({"singleton_condition_array", "explicit_or_eligibility",
                         "gpa_scale_unverified", "reused_relevance_evidence",
                         "impossible_condition_conflict", "relevance_from_matched_include"})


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
