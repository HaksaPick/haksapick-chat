"""Validate semantic judgments and apply the agreed read-only recommendation policy."""
from datetime import datetime, timedelta, timezone

from app.notice.analysis import content_digest, validate_interpretation
from app.schemas.recommendation import (
    RecommendationInput, RecommendationJudgment, RecommendationResult,
)

KST = timezone(timedelta(hours=9))


class RecommendationError(ValueError):
    """Safe policy/contract failure; never return raw validation details."""


def validate_request(request: RecommendationInput) -> None:
    notice, analysis = request.notice, request.analysis
    digest = content_digest(notice)
    if (analysis.notice_id != notice.notice_id
            or analysis.content_sha256 != digest
            or analysis.notice_version != (notice.version or "sha256:" + digest)
            or analysis.source_url != notice.source_url
            or analysis.published_at != notice.published_at):
        raise RecommendationError("analysis_source_mismatch")
    validate_interpretation(notice, analysis.interpretation)
    ids = [c.condition_id for c in request.confirmed_preferences.conditions]
    if len(ids) != len(set(ids)):
        raise RecommendationError("duplicate_condition_id")
    if any(not c.text.strip() or not c.condition_id.strip()
           for c in request.confirmed_preferences.conditions):
        raise RecommendationError("blank_condition")
    if len(request.model_dump_json().encode("utf-8")) > 192 * 1024:
        raise RecommendationError("recommendation_context_limit")


def validate_judgment(request, judgment):
    if judgment.notice_id != request.notice.notice_id:
        raise RecommendationError("judgment_notice_mismatch")
    expected = {c.condition_id: c for c in request.confirmed_preferences.conditions
                if c.scope == "notices"}
    assessments = {c.condition_id: c for c in judgment.conditions}
    if len(assessments) != len(judgment.conditions) or set(expected) != set(assessments):
        raise RecommendationError("condition_coverage_mismatch")
    evidence = list(judgment.relevance_evidence) + list(judgment.eligibility_evidence)
    for a in judgment.conditions:
        evidence.extend(a.evidence)
    for e in evidence:
        source = request.notice.title if e.field == "title" else request.notice.content
        if not source or e.quote not in source:
            raise RecommendationError("judgment_evidence_not_in_source")
    for field in judgment.profile_fields:
        if getattr(request.academic_profile, field) is None:
            raise RecommendationError("missing_profile_fact")
    kind = request.analysis.interpretation.eligibility_kind
    if judgment.eligibility in {"met_stated_requirements", "unmet"} and kind != "stated":
        raise RecommendationError("eligibility_without_stated_requirements")
    if judgment.eligibility == "not_applicable" and kind != "not_applicable":
        raise RecommendationError("eligibility_not_applicable_mismatch")
    if judgment.eligibility in {"met_stated_requirements", "unmet"}:
        # References are grounded, but their semantic entailment is evaluated separately.
        requirements = {(e.field, e.quote) for fact in request.analysis.interpretation.requirements
                        for e in fact.evidence}
        if not any((e.field, e.quote) in requirements for e in judgment.eligibility_evidence):
            raise RecommendationError("eligibility_requirement_evidence_required")
    include = [a for cid, a in assessments.items() if expected[cid].polarity == "include"]
    exclude = [a for cid, a in assessments.items() if expected[cid].polarity == "exclude"]
    if judgment.relevance == "low" and any(a.match == "matched" for a in include):
        raise RecommendationError("relevance_condition_conflict")
    if judgment.condition_conflict and not (
        any(a.match != "not_matched" for a in include)
        and any(a.match != "not_matched" for a in exclude)
    ):
        raise RecommendationError("condition_conflict_without_conditions")
    return expected, assessments


def deadline_status(deadline, now):
    if now.tzinfo is None or now.utcoffset() is None:
        raise RecommendationError("timezone_required")
    if deadline.kind in {"unknown", "not_applicable"}:
        return deadline.kind
    if deadline.kind == "open_ended":
        return "open"
    local = now.astimezone(KST)
    if local.date() > deadline.date:
        return "past"
    if local.date() < deadline.date:
        return "open"
    if deadline.local_time is None:
        # Date-only deadline: do not assume midnight or a precise closing time.
        return "unknown"
    return "past" if local.strftime("%H:%M") > deadline.local_time else "open"


def apply_policy(request: RecommendationInput, judgment: RecommendationJudgment,
                 now: datetime) -> RecommendationResult:
    request = RecommendationInput.model_validate(request)
    judgment = RecommendationJudgment.model_validate(judgment)
    validate_request(request)
    conditions, assessments = validate_judgment(request, judgment)
    matched = [c for cid, c in conditions.items() if assessments[cid].match == "matched"]
    includes = [assessments[cid] for cid, c in conditions.items() if c.polarity == "include"]
    include_unmatched = bool(includes) and all(a.match == "not_matched" for a in includes)
    include_unconfirmed = bool(includes) and not any(a.match == "matched" for a in includes)
    ambiguous_exclusion = any(assessments[cid].match == "unknown"
                              for cid, c in conditions.items() if c.polarity == "exclude")
    ambiguous = (include_unconfirmed and not include_unmatched) or ambiguous_exclusion or any(
        assessments[cid].match == "unknown" for cid, c in conditions.items()
        if c.polarity == "include" and c.strength == "required")
    hard_exclude = any(c.polarity == "exclude" and c.strength == "required" for c in matched)
    soft_exclude = any(c.polarity == "exclude" and c.strength == "preferred" for c in matched)
    required_include = any(c.polarity == "include" and c.strength == "required" for c in matched)
    exclusion = ("ambiguous" if judgment.condition_conflict else "required_match" if hard_exclude
                 else "ambiguous" if ambiguous_exclusion else "preferred_match" if soft_exclude else "none")
    deadline = request.analysis.interpretation.deadline
    status = deadline_status(deadline, now)
    reasons = []
    if hard_exclude:
        reasons.append("required_exclude_match")
    if soft_exclude:
        reasons.append("preferred_exclude_match")
    if required_include:
        reasons.append("required_include_match")
    if judgment.condition_conflict:
        reasons.append("condition_conflict")
    if ambiguous:
        reasons.append("condition_uncertain")
    if include_unmatched:
        reasons.append("include_unmatched")
    if judgment.relevance in {"low", "unknown"}:
        reasons.append("relevance_" + judgment.relevance)
    if judgment.eligibility in {"unmet", "unknown"}:
        reasons.append("eligibility_" + judgment.eligibility)
    if status in {"past", "unknown"}:
        reasons.append("deadline_" + status)
    if not request.notice.source_url:
        reasons.append("source_missing")
    if judgment.condition_conflict:
        bucket = "review"
    elif hard_exclude:
        bucket = "excluded"
    elif include_unmatched:
        bucket = "not_relevant"
    elif judgment.relevance == "low" and not ambiguous:
        bucket = "not_relevant"
    elif status == "past":
        bucket = "past"
    elif judgment.eligibility == "unmet":
        bucket = "ineligible"
    elif (ambiguous or judgment.relevance in {"unknown", "low"}
          or judgment.eligibility == "unknown" or status == "unknown"
          or not request.notice.source_url):
        bucket = "review"
    else:
        bucket = "recommend"
    if not reasons:
        reasons.append("relevant_and_no_known_blocker")
    return RecommendationResult(
        notice_id=request.notice.notice_id, notice_version=request.analysis.notice_version,
        content_sha256=request.analysis.content_sha256, preference_version=request.preference_version,
        source_url=request.notice.source_url, relevance=judgment.relevance,
        eligibility=judgment.eligibility, deadline=deadline, deadline_status=status,
        exclusion_match=exclusion, primary_bucket=bucket, reason_codes=tuple(reasons),
        required_include_match=required_include, preferred_exclude_match=soft_exclude,
        judgment=judgment,
    )


def recommendation_sort_key(result: RecommendationResult):
    """Within a bucket: preferred exclusion last, required include first, relevance next."""
    return (result.preferred_exclude_match, not result.required_include_match,
            {"high": 0, "medium": 1, "low": 2, "unknown": 3}[result.relevance])
