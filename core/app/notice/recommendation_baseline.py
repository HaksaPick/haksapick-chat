"""Conservative non-LLM comparison baseline; not a production semantic classifier."""
import re
import unicodedata

from app.notice.recommendation import validate_request
from app.schemas.recommendation import RecommendationInput, RecommendationJudgment


def _norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _eligibility(request):
    analysis = request.analysis.interpretation
    profile = request.academic_profile
    if analysis.eligibility_kind == "not_applicable":
        return ("not_applicable", "명시된 공통 분석상 자격 적용 없음",
                analysis.kind_evidence, ())
    if analysis.eligibility_kind != "stated":
        return "unknown", "명시 자격 확인 필요", (), ()
    # Only explicit simple enrollment/year clauses; arbitrary requirements,
    # negation and OR are intentionally unsupported.
    results, evidence, fields = [], [], set()
    for fact in analysis.requirements:
        quote = fact.evidence[0].quote.strip()
        m = re.fullmatch(r"(?:지원 대상:\s*|대상:\s*)?(?:(\d)학년 이상 )?(?:모든 )?재학생", quote)
        if not m or profile.enrollment_status not in {"enrolled", "on_leave", "graduated"}:
            return "unknown", "기준선에서 전체 자격을 검증할 수 없음", (), ()
        fields.add("enrollment_status")
        met = profile.enrollment_status == "enrolled"
        if m[1] is not None:
            if profile.year is None:
                return "unknown", "학년 정보 없음", (), ()
            fields.add("year")
            met = met and profile.year >= int(m[1])
        results.append(met)
        evidence.append(fact.evidence[0])
    return ("met_stated_requirements" if all(results) else "unmet",
            "명시된 단순 학년·재학 조건 비교", tuple(evidence), tuple(sorted(fields)))


class LexicalRecommendationInterpreter:
    def interpret(self, request: RecommendationInput) -> RecommendationJudgment:
        request = RecommendationInput.model_validate(request)
        validate_request(request)
        title = request.notice.title or ""
        assessments = []
        matched = []
        for condition in request.confirmed_preferences.conditions:
            if condition.scope != "notices":
                continue
            # A literal title match is a weak relevance baseline, never a hard
            # exclusion. Nonmatches remain unknown instead of implying irrelevance.
            hit = bool(title and _norm(condition.text) in _norm(title) and len(title) <= 600)
            positive = hit and condition.polarity == "include"
            evidence = [{"field": "title", "quote": title}] if hit else []
            if positive:
                matched.extend(evidence)
            assessments.append({"condition_id": condition.condition_id,
                                "match": "matched" if positive else "unknown",
                                "reason": "제목 문자열 일치" if positive else "의미 판단 필요",
                                "evidence": evidence})
        eligibility, reason, evidence, fields = _eligibility(request)
        return RecommendationJudgment.model_validate({
            "notice_id": request.notice.notice_id,
            "relevance": "medium" if matched else "unknown",
            "relevance_reason": "제목 일치 기준선" if matched else "의미 관련성 확인 필요",
            "relevance_evidence": matched[:1],
            "eligibility": eligibility, "eligibility_reason": reason,
            "eligibility_evidence": evidence, "profile_fields": fields,
            "conditions": assessments, "condition_conflict": False,
        })
