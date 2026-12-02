"""Keep a personal eligibility followup separate from literal source search filters."""
import re
from app.schemas.dialogue import DialogueRequest, SearchPlan
from app.dialogue.notice_intent import requires_independent_lookup


def compact(value):
    return re.sub(r"\s+", "", value).casefold()


def normalize_eligibility_refinement(plan: SearchPlan, request: DialogueRequest):
    message = compact(request.message)
    independent = plan.mode == "search" and requires_independent_lookup(request)
    comparison = plan.mode in {"search","refine"} and plan.eligibility_check
    if not independent and not comparison:
        return plan, []
    changes, reasons = {}, []
    profile_terms = {"학부", "학부생", "대학생", "재학생", "재학", "휴학", "휴학생",
                     "지원자격", "지원대상", "신청자격", "지원가능", "대상", "학년"}
    if request.academic_profile and request.academic_profile.department:
        profile_terms.add(compact(request.academic_profile.department))
    def is_profile_term(term):
        value = compact(term)
        # Ordinary searches preserve explicit literal qualifiers. Eligibility
        # tasks compare profile facts rather than require their literal wording.
        return (comparison or value not in message) and (value in profile_terms or bool(
            re.fullmatch(r"[1-9](?:[~～-][1-9])?학년(?:이상|이하|초과|미만)?", value)))
    groups = [[term for term in group if not is_profile_term(term)] for group in plan.groups]
    groups = [group for group in groups if group]
    if groups != plan.groups:
        changes["groups"] = groups
        reasons.append("profile_comparison_not_literal_keyword")
    # Date/source origins are checked by the provider-task compiler. Absence
    # from a phrase list cannot prove that a user did not request a filter.
    return (plan.model_copy(update=changes) if changes else plan), reasons
