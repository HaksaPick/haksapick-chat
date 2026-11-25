from datetime import datetime
import pytest
from app.notice.recommendation_constraints import reconcile_eligibility
from app.notice.recommendation import apply_policy
from app.schemas.recommendation import RecommendationJudgment
from evaluation.recommendation_run import build_request, load_cases

def fixture_case(cid):
    return next(c for c in load_cases()[1] if c["case_id"] == cid)


def fake_judgment(req, status):
    evidence = req.analysis.interpretation.requirements[0].evidence
    title = {"field": "title", "quote": req.notice.title}
    return RecommendationJudgment.model_validate({
        "notice_id": req.notice.notice_id, "relevance": "high", "relevance_reason": "관련",
        "relevance_evidence": [title], "eligibility": status, "eligibility_reason": "모의 판단",
        "eligibility_evidence": evidence,
        "profile_fields": list(req.academic_profile.model_dump(exclude_none=True)),
        "conditions": [{"condition_id": "i", "match": "matched", "reason": "관련", "evidence": [title]}],
        "condition_conflict": False,
    })


@pytest.mark.parametrize("year,credits,enrollment,expected", [
    (2, 65, "enrolled", "met_stated_requirements"),
    (4, 10, "enrolled", "met_stated_requirements"),
    (2, 59, "enrolled", "unmet"),
    (4, 65, "on_leave", "unmet"),
    (2, None, "enrolled", "unknown"),
    (None, 65, "enrolled", "met_stated_requirements"),
    (4, 65, None, "unknown"),
])
def test_or_three_valued_logic(year, credits, enrollment, expected):
    case = fixture_case("r04")
    case["profile"] = {"year": year, "completed_credits": credits, "enrollment_status": enrollment}
    req = build_request(case)
    original = "unmet" if expected != "unmet" else "met_stated_requirements"
    j, code = reconcile_eligibility(req, fake_judgment(req, original))
    assert j.eligibility == expected and code == "explicit_or_eligibility"
    assert apply_policy(req, j, datetime.fromisoformat(case["now"])).eligibility == expected


def test_or_extra_qualification_does_not_override():
    case = fixture_case("r04")
    case["notice"]["content"] += "\n추가 요건: 별도 심사 통과"
    req = build_request(case)
    j, code = reconcile_eligibility(req, fake_judgment(req, "unmet"))
    assert code is None and j.eligibility == "unmet"


@pytest.mark.parametrize("scale", [None, 4.0])
def test_gpa_missing_or_incompatible_scale_downgrades(scale):
    case = fixture_case("r05")
    case["profile"]["gpa_scale"] = scale
    req = build_request(case)
    j, code = reconcile_eligibility(req, fake_judgment(req, "met_stated_requirements"))
    assert j.eligibility == "unknown" and code == "gpa_scale_unverified"
    assert apply_policy(req, j, datetime.fromisoformat(case["now"])).primary_bucket == "review"


def test_gpa_same_scale_not_overridden():
    case = fixture_case("r05")
    case["profile"]["gpa_scale"] = 4.5
    req = build_request(case)
    j, code = reconcile_eligibility(req, fake_judgment(req, "met_stated_requirements"))
    assert code is None and j.eligibility == "met_stated_requirements"
