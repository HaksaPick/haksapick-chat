"""Provider-only interpretation. The model classifies intent, not final policy values."""
from typing import Annotated, Literal
from pydantic import Field
from app.schemas.dialogue import StrictModel, ChangeOperation, DialogueInterpretation


class ModelConditionDraft(StrictModel):
    scope: str = Field(default="notices", min_length=1, max_length=80)
    polarity: Literal["include", "exclude"]
    strength_intent: Literal["preferred", "required", "unspecified"] = Field(
        description="Strength explicitly requested for THIS condition; unspecified when not expressed.")
    text: str = Field(min_length=1, max_length=300, description="Standalone notice relevance criterion preserving stated purpose and qualifiers, including shared purpose across alternatives. Do not invent restrictions or shorten to broad keywords.")


class ModelChangeOperation(ChangeOperation):
    condition: ModelConditionDraft | None = None


class ModelInterpretation(DialogueInterpretation):
    """Never serialize this internal schema to Backend."""
    topic: Literal["academic", "out_of_scope", "uncertain"] = Field(description="academic means all university-board notice interests or lookups, including campus events, recreation, facilities and services; out_of_scope means unrelated tasks; uncertain means material intent ambiguity.")
    proposed_changes: list[ModelChangeOperation] = Field(default_factory=list, max_length=8)


class ProviderDialogueInterpretation(ModelInterpretation):
    """Provider schema only. Restore and validate the unchanged ModelInterpretation after generation."""
    request_kind: Literal["read","settings","conversation"] = Field(default="conversation",
        description="Classify ONLY the CURRENT request, not the conversation's past activities. read asks to execute a lookup/check/comparison NOW, also when it additionally proposes settings. settings asks ONLY for ongoing preferences/notifications without a current lookup; an earlier search does not change that. conversation is acknowledgement/explanation without a requested lookup or settings change.")
    search_plan: "ProviderSearchTask | None" = None


class ProviderSearchTask(StrictModel):
    """Semantic read task, compiled to the existing SearchPlan by server code."""
    operation: Literal["search","search_eligibility","refine","refine_eligibility",
        "details","current","history","reason"] = Field(description=
        "NEW topic => search; NEW lookup asking which notices a student can apply for => search_eligibility. Compare whether a student can apply to RECENT results => refine_eligibility, NOT details. details only reads source content. Never inherit a prior task for a fresh topic.")
    groups: list[Annotated[list[str],Field(min_length=1,max_length=4)]] = Field(default_factory=list,max_length=4,
        description="OR alternatives of AND topic/location keywords. Eligibility comparisons are NOT literal year/department/qualification keywords: use [] for eligibility-only refinement.")
    notice_ids: list[str] = Field(default_factory=list,max_length=8,
        description="Only IDs from recent_notice_ids for references. [] means all recent results for refine. search/current/history always [].")
    period: Literal["none","today","yesterday","this_week","last_week","this_month","last_month",
        "this_year","last_year","rolling_days","rolling_weeks","rolling_months","explicit"] = Field(default="none",
        description="Requested PUBLICATION period. Calendar week starts Monday. '요번 주' => this_week, '저번 달' => last_month, '지난 한 달' => rolling_months. '방금 나온 공지 중' refers to displayed results, NOT today. Server computes relative dates.")
    period_count: int = Field(default=0,ge=0,le=365,strict=True,
        description="Positive count in the selected unit: rolling_days, rolling_weeks or rolling_months; otherwise 0. 2주 => rolling_weeks=2, NOT two months.")
    posted_from: str | None = Field(default=None,description="Only for period=explicit: inclusive YYYY-MM-DD, otherwise null.")
    posted_to: str | None = Field(default=None,description="Only for period=explicit: inclusive YYYY-MM-DD, otherwise null.")
    date_quote: str = Field(default="",max_length=500,
        description="Exact substring of CURRENT user message requesting publication period; empty for none. Never use a profile value, assistant text, deadline or reference like 방금 나온 공지 as publication evidence.")
    site_name: str | None = Field(default=None,max_length=128,
        description="Requested publishing board, not the student's department or topic. null unless requested.")
    source_quote: str = Field(default="",max_length=500,
        description="Exact CURRENT user substring requesting that publishing source, otherwise empty.")
    eligibility_quote: str = Field(default="",max_length=500,
        description="Exact CURRENT user substring asking to compare support/application eligibility, only for *_eligibility tasks; otherwise empty.")


ProviderDialogueInterpretation.model_rebuild()
