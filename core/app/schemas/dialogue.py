"""Strict, framework-independent contracts for dialogue interpretations."""
from __future__ import annotations

from typing import Annotated, Literal
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator
from app.schemas.notice import NoticeModel


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always")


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


class ConditionDraft(StrictModel):
    scope: str = Field(default="notices", min_length=1, max_length=80)
    polarity: Literal["include", "exclude"]
    strength: Literal["preferred", "required"] = "preferred"
    text: str = Field(min_length=1, max_length=300)


class ConfirmedCondition(ConditionDraft):
    condition_id: str = Field(min_length=1, max_length=128)


class ConfirmedPreferences(StrictModel):
    conditions: list[ConfirmedCondition] = Field(default_factory=list, max_length=100)


class ChangeOperation(StrictModel):
    operation: Literal["add", "update", "remove"]
    target_condition_id: str | None = Field(default=None, max_length=128)
    condition: ConditionDraft | None = None

    @model_validator(mode="after")
    def check_target_and_payload(self) -> "ChangeOperation":
        if self.operation == "add" and (self.target_condition_id is not None or self.condition is None):
            raise ValueError("add requires a condition and no target_condition_id")
        if self.operation == "update" and (not self.target_condition_id or self.condition is None):
            raise ValueError("update requires target_condition_id and condition")
        if self.operation == "remove" and (not self.target_condition_id or self.condition is not None):
            raise ValueError("remove requires only target_condition_id")
        return self


class RecentTurn(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class PendingProposal(StrictModel):
    proposal_id: str = Field(min_length=1, max_length=128)
    base_preference_version: int = Field(ge=0)
    operations: list[ChangeOperation] = Field(min_length=1, max_length=8)


class SearchPlan(StrictModel):
    """Untrusted read-only plan, never SQL or an authorization grant."""
    mode: Literal["search", "refine", "details", "current", "history", "reason"]
    groups: list[Annotated[list[str], Field(min_length=1, max_length=4)]] = Field(default_factory=list, max_length=4)
    notice_ids: list[str] = Field(default_factory=list, max_length=8)
    posted_from: date | None = None
    posted_to: date | None = None
    site_name: str | None = Field(default=None, min_length=1, max_length=128)
    eligibility_check: bool = False

    @field_validator("groups")
    @classmethod
    def validate_groups(cls, groups):
        if any(not 1 <= len(group) <= 4 for group in groups):
            raise ValueError("invalid_search_groups")
        if any(not isinstance(t, str) or not 1 <= len(t.strip()) <= 80
               or len(t) > 80 or any(ord(c) < 32 for c in t)
               for group in groups for t in group):
            raise ValueError("invalid_search_term")
        return groups

    @field_validator("notice_ids")
    @classmethod
    def validate_ids(cls, ids):
        if len(set(ids)) != len(ids) or any(not i.isascii() or not i.isdecimal()
                    or len(i) > 19 or not 0 < int(i) <= 9223372036854775807 for i in ids):
            raise ValueError("invalid_search_ids")
        return ids

    @model_validator(mode="after")
    def shape(self):
        if self.site_name is not None and (self.mode not in {"search", "refine"} or not self.site_name.strip() or any(ord(c)<32 for c in self.site_name)):
            raise ValueError("invalid_site_filter")
        if self.eligibility_check and self.mode not in {"search", "refine"}:
            raise ValueError("invalid_eligibility_filter")
        if self.mode == "search" and ((not self.groups and not self.posted_from and not self.posted_to) or self.notice_ids):
            raise ValueError("search_requires_terms")
        if (self.mode == "refine" and not self.groups and not self.posted_from
                and not self.posted_to and not self.eligibility_check):
            raise ValueError("refine_requires_terms")
        if self.mode in {"details", "reason"} and not self.notice_ids:
            raise ValueError("details_requires_references")
        if self.mode in {"current", "history"} and (self.groups or self.notice_ids or self.posted_from or self.posted_to):
            raise ValueError("invalid_saved_result_query")
        if self.mode in {"details", "reason"} and (self.posted_from or self.posted_to):
            raise ValueError("invalid_reference_date_filter")
        if self.posted_from and self.posted_to and self.posted_from > self.posted_to:
            raise ValueError("invalid_search_date_range")
        return self


class DialogueRequest(StrictModel):
    message: str = Field(min_length=1, max_length=2000)
    preference_version: int = Field(ge=0)
    confirmed_preferences: ConfirmedPreferences = Field(default_factory=ConfirmedPreferences)
    recent_history: list[RecentTurn] = Field(default_factory=list, max_length=12)
    pending_proposal: PendingProposal | None = None
    unresolved_question: str | None = Field(default=None, max_length=500)
    trace_id: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    notice_search_enabled: bool = False
    recent_notice_ids: list[str] = Field(default_factory=list, max_length=8)
    today_kst: date | None = None
    academic_profile: AcademicProfile | None = None


class DialogueInterpretation(StrictModel):
    decision: Literal["ask", "propose", "no_change"]
    assistant_message: str = Field(min_length=1, max_length=2000)
    proposed_changes: list[ChangeOperation] = Field(default_factory=list, max_length=8)
    clarification: str | None = Field(default=None, min_length=1, max_length=500)
    search_plan: SearchPlan | None = None

    @model_validator(mode="after")
    def check_decision_consistency(self) -> "DialogueInterpretation":
        if self.decision == "propose":
            if not self.proposed_changes or self.clarification is not None:
                raise ValueError("propose requires changes and no clarification")
        elif self.decision == "ask":
            if self.proposed_changes or not self.clarification or self.search_plan is not None:
                raise ValueError("ask requires clarification and no proposed changes")
        elif self.proposed_changes or self.clarification is not None:
            raise ValueError("no_change must not propose changes or ask a clarification")
        return self


class DialogueResponse(DialogueInterpretation):
    trace_id: str = Field(min_length=1, max_length=64)


def validate_proposed_targets(request: DialogueRequest, result: DialogueInterpretation) -> None:
    """Reject made-up existing IDs; final user ownership is still Backend's job."""
    confirmed = {c.condition_id for c in request.confirmed_preferences.conditions}
    seen: set[str] = set()
    for change in result.proposed_changes:
        if change.operation in ("update", "remove"):
            target = change.target_condition_id
            if target not in confirmed:
                raise ValueError("proposed change targets a nonexistent confirmed condition")
            if target in seen:
                raise ValueError("same confirmed condition targeted more than once")
            seen.add(target)
