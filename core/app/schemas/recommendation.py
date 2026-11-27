"""B-internal recommendation contract; not an approved team HTTP/DB schema."""
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import Deadline, Evidence, NoticeAnalysis, NoticeInput, NoticeModel

Relevance = Literal["high", "medium", "low", "unknown"]
Eligibility = Literal["met_stated_requirements", "unmet", "unknown", "not_applicable"]
Bucket = Literal["recommend", "review", "ineligible", "past", "excluded", "not_relevant"]
DeadlineStatus = Literal["open", "past", "unknown", "not_applicable"]
ExclusionMatch = Literal["required_match", "preferred_match", "none", "ambiguous"]


class AcademicProfile(NoticeModel):
    department: str | None = Field(default=None, min_length=1, max_length=120)
    year: int | None = Field(default=None, ge=1, le=10, strict=True)
    enrollment_status: Literal["enrolled", "on_leave", "graduated", "other"] | None = None
    completed_credits: int | None = Field(default=None, ge=0, le=500, strict=True)
    previous_term_gpa: float | None = Field(default=None, ge=0, le=5, allow_inf_nan=False)
    # GPA scale is deliberately not inferred. Do not assert a comparison if ambiguous.
    gpa_scale: float | None = Field(default=None, gt=0, le=5, allow_inf_nan=False)

    @field_validator("department")
    @classmethod
    def nonblank_department(cls, value):
        if value is not None and not value.strip():
            raise ValueError("blank_department")
        return value

    @model_validator(mode="after")
    def check_gpa(self):
        if (self.previous_term_gpa is not None and self.gpa_scale is not None
                and self.previous_term_gpa > self.gpa_scale):
            raise ValueError("gpa_exceeds_scale")
        return self


ProfileField = Literal["department", "year", "enrollment_status", "completed_credits",
                       "previous_term_gpa", "gpa_scale"]


class RecommendationInput(NoticeModel):
    notice: NoticeInput
    analysis: NoticeAnalysis
    preference_version: int = Field(ge=0, strict=True)
    confirmed_preferences: ConfirmedPreferences
    academic_profile: AcademicProfile = Field(default_factory=AcademicProfile)


class ConditionAssessment(NoticeModel):
    condition_id: str = Field(min_length=1, max_length=128)
    match: Literal["matched", "not_matched", "unknown"]
    reason: str = Field(min_length=1, max_length=300)
    evidence: tuple[Evidence, ...] = Field(default_factory=tuple, max_length=3)

    @model_validator(mode="after")
    def require_grounding(self):
        if not self.reason.strip() or (self.match != "unknown" and not self.evidence):
            raise PydanticCustomError("condition_grounding_required", "condition_grounding_required")
        return self


class RecommendationJudgment(NoticeModel):
    """Untrusted semantic result. No final bucket, deadline or metadata authority."""
    notice_id: str = Field(min_length=1, max_length=255)
    relevance: Relevance
    relevance_reason: str = Field(min_length=1, max_length=500)
    relevance_evidence: tuple[Evidence, ...] = Field(default_factory=tuple, max_length=4)
    eligibility: Eligibility
    eligibility_reason: str = Field(min_length=1, max_length=500)
    eligibility_evidence: tuple[Evidence, ...] = Field(default_factory=tuple, max_length=8)
    profile_fields: tuple[ProfileField, ...] = Field(default_factory=tuple, max_length=6)
    conditions: tuple[ConditionAssessment, ...] = Field(max_length=100)
    condition_conflict: bool = Field(strict=True)

    @model_validator(mode="after")
    def check_grounding(self):
        if not self.relevance_reason.strip() or not self.eligibility_reason.strip():
            raise PydanticCustomError("blank_judgment_reason", "blank_judgment_reason")
        if self.relevance != "unknown" and not self.relevance_evidence:
            raise PydanticCustomError("relevance_evidence_required", "relevance_evidence_required")
        if self.eligibility != "unknown" and not self.eligibility_evidence:
            raise PydanticCustomError("eligibility_evidence_required", "eligibility_evidence_required")
        if self.eligibility in {"met_stated_requirements", "unmet"} and not self.profile_fields:
            raise PydanticCustomError("eligibility_profile_required", "eligibility_profile_required")
        if len(set(self.profile_fields)) != len(self.profile_fields):
            raise PydanticCustomError("duplicate_profile_field", "duplicate_profile_field")
        return self


class WireCondition(NoticeModel):
    """Provider-only object; condition ID is the enclosing map key."""
    match: Literal["matched", "not_matched", "unknown"]
    reason: str = Field(min_length=1, max_length=300)
    evidence: tuple[Evidence, ...] = Field(max_length=3)


class RecommendationWireJudgment(NoticeModel):
    """Transport contract; policy and public/domain schemas remain unchanged."""
    notice_id: str = Field(min_length=1, max_length=255)
    relevance: Relevance
    relevance_reason: str = Field(min_length=1, max_length=500)
    relevance_evidence: tuple[Evidence, ...] = Field(default_factory=tuple, max_length=4)
    eligibility: Eligibility
    eligibility_reason: str = Field(min_length=1, max_length=500)
    eligibility_requirement_ids: tuple[Annotated[int, Field(strict=True, ge=1, le=8)], ...] = Field(max_length=8)
    profile_fields: tuple[ProfileField, ...] = Field(max_length=6)
    conditions: dict[str, WireCondition] = Field(max_length=100)
    condition_conflict: bool = Field(strict=True)


EvidenceId = Annotated[int, Field(strict=True, ge=1, le=100)]


class ProviderCondition(WireCondition):
    condition_id: str = Field(min_length=1, max_length=128)
    evidence: tuple[EvidenceId, ...] = Field(max_length=3, description="IDs from evidence_catalog; never copy quotation text")


class RecommendationProviderJudgment(RecommendationWireJudgment):
    """Fixed provider tool schema; internal keyed/domain contracts are unchanged."""
    conditions: tuple[ProviderCondition, ...] = Field(max_length=100)
    relevance_evidence: tuple[EvidenceId, ...] = Field(default_factory=tuple, max_length=4, description="IDs from evidence_catalog")


class RecommendationResult(NoticeModel):
    notice_id: str
    notice_version: str
    content_sha256: str
    preference_version: int
    source_url: str | None
    relevance: Relevance
    eligibility: Eligibility
    deadline: Deadline
    deadline_status: DeadlineStatus
    exclusion_match: ExclusionMatch
    primary_bucket: Bucket
    reason_codes: tuple[str, ...]
    required_include_match: bool
    preferred_exclude_match: bool
    judgment: RecommendationJudgment
