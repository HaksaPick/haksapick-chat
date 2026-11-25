"""Development-only internal batch contract; no user identity or DB writes."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.notice.crawler_adapter import CrawlerNoticeProjection, adapt_crawler_notice
from app.notice.metadata import MetadataScope, filter_metadata
from app.notice.pipeline import PipelineFailure, RecommendationPipeline
from app.notice.query_expansion import include_conditions
from app.notice.retrieval import RetrievalStrategy
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeModel
from app.schemas.recommendation import AcademicProfile, RecommendationResult

# Provisional synchronous development cap, not a team production throughput SLA.
MAX_REQUEST_NOTICES = 3


class RecommendationBatchRequest(NoticeModel):
    preference_version: int = Field(strict=True, ge=0)
    confirmed_preferences: ConfirmedPreferences
    academic_profile: AcademicProfile = Field(default_factory=AcademicProfile)
    selected_site_ids: tuple[str, ...] = Field(max_length=100)
    notices: tuple[CrawlerNoticeProjection, ...] = Field(max_length=MAX_REQUEST_NOTICES)

    @model_validator(mode="after")
    def check_batch(self):
        include_conditions(self.confirmed_preferences)
        if self.selected_site_ids:
            MetadataScope(board_ids=self.selected_site_ids)
        if len({r.notice_id for r in self.notices}) != len(self.notices):
            raise ValueError("duplicate_notice_id")
        return self


class RecommendationBatchResponse(NoticeModel):
    preference_version: int
    evaluated_at: datetime
    status: Literal["complete", "partial", "failed"]
    input_count: int
    excluded_notice_ids: tuple[str, ...]
    results: tuple[RecommendationResult, ...]
    failures: tuple[PipelineFailure, ...]
    retrieval_used: RetrievalStrategy
    retrieval_positive_count: int
    retrieval_fallback_reason: str | None


def prepare_batch(request: RecommendationBatchRequest):
    # Validate every row before paid work. Never hide malformed data as irrelevant.
    records = tuple(adapt_crawler_notice(r) for r in request.notices)
    if not request.selected_site_ids:
        return (), tuple(r.notice.notice_id for r in records)
    selected = filter_metadata(records, MetadataScope(board_ids=request.selected_site_ids))
    return tuple(r.notice for r in selected.kept), tuple(r.notice_id for r in selected.excluded)


def execute_batch(request, prepared, pipeline: RecommendationPipeline, *, now: datetime):
    notices, excluded = prepared
    batch = pipeline.run(notices, confirmed_preferences=request.confirmed_preferences,
                         preference_version=request.preference_version,
                         academic_profile=request.academic_profile, now=now)
    status = ("partial" if batch.results else "failed") if batch.failures else "complete"
    return RecommendationBatchResponse(
        preference_version=batch.preference_version, evaluated_at=batch.evaluated_at,
        status=status, input_count=len(request.notices), excluded_notice_ids=excluded,
        results=batch.results, failures=batch.failures, retrieval_used=batch.retrieval_used,
        retrieval_positive_count=batch.retrieval_positive_count,
        retrieval_fallback_reason=batch.retrieval_fallback_reason,
    )
