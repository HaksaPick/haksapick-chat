"""Development-only internal batch contract; no user identity or DB writes."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator, field_validator, ValidationError

from app.notice.crawler_adapter import CrawlerNoticeProjection, adapt_crawler_notice
from app.notice.metadata import MetadataScope, filter_metadata
from app.notice.pipeline import PipelineFailure, RecommendationPipeline
from app.notice.query_expansion import include_conditions
from app.notice.retrieval import RetrievalStrategy
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeModel, NoticeAnalysis
from app.schemas.recommendation import AcademicProfile, RecommendationResult

# Provisional synchronous development cap, not a team production throughput SLA.
MAX_REQUEST_NOTICES = 3


class CachedAnalysis(NoticeModel):
    analysis_revision: str = Field(min_length=1, max_length=256)
    analysis: NoticeAnalysis


class RecommendationBatchRequest(NoticeModel):
    preference_version: int = Field(strict=True, ge=0)
    confirmed_preferences: ConfirmedPreferences
    academic_profile: AcademicProfile = Field(default_factory=AcademicProfile)
    selected_site_ids: tuple[str, ...] = Field(max_length=100)
    notices: tuple[CrawlerNoticeProjection, ...] = Field(max_length=MAX_REQUEST_NOTICES)
    cached_analyses: tuple[CachedAnalysis, ...] = Field(default_factory=tuple, max_length=MAX_REQUEST_NOTICES)

    @field_validator("cached_analyses", mode="before")
    @classmethod
    def discard_malformed_cache(cls, value):
        if not isinstance(value, (list, tuple)) or len(value) > MAX_REQUEST_NOTICES:
            raise ValueError("invalid_cached_analysis_batch")
        valid = []
        for entry in value:
            try:
                valid.append(CachedAnalysis.model_validate(entry))
            except ValidationError:
                # Corruption is a cache miss, not a recommendation result.
                continue
        return tuple(valid)

    @model_validator(mode="after")
    def check_batch(self):
        include_conditions(self.confirmed_preferences)
        if self.selected_site_ids:
            MetadataScope(board_ids=self.selected_site_ids)
        if len({r.notice_id for r in self.notices}) != len(self.notices):
            raise ValueError("duplicate_notice_id")
        ids = [a.analysis.notice_id for a in self.cached_analyses]
        if len(ids) != len(set(ids)) or not set(ids) <= {str(n.notice_id) for n in self.notices}:
            raise ValueError("invalid_cached_analysis_ids")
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
    common_analyses: tuple[CachedAnalysis, ...] = ()
    cache_hits: int = 0


def prepare_batch(request: RecommendationBatchRequest):
    # Validate every row before paid work. Never hide malformed data as irrelevant.
    records = tuple(adapt_crawler_notice(r) for r in request.notices)
    if not request.selected_site_ids:
        return (), tuple(r.notice.notice_id for r in records)
    selected = filter_metadata(records, MetadataScope(board_ids=request.selected_site_ids))
    return tuple(r.notice for r in selected.kept), tuple(r.notice_id for r in selected.excluded)


def execute_batch(request, prepared, pipeline: RecommendationPipeline, *, now: datetime):
    notices, excluded = prepared
    supplied = {entry.analysis.notice_id: entry.analysis for entry in request.cached_analyses
                if entry.analysis_revision == pipeline.analysis_revision}
    batch = pipeline.run(notices, confirmed_preferences=request.confirmed_preferences,
                         preference_version=request.preference_version,
                         academic_profile=request.academic_profile, now=now, supplied_analyses=supplied)
    status = ("partial" if batch.results else "failed") if batch.failures else "complete"
    return RecommendationBatchResponse(
        preference_version=batch.preference_version, evaluated_at=batch.evaluated_at,
        status=status, input_count=len(request.notices), excluded_notice_ids=excluded,
        results=batch.results, failures=batch.failures, retrieval_used=batch.retrieval_used,
        retrieval_positive_count=batch.retrieval_positive_count,
        retrieval_fallback_reason=batch.retrieval_fallback_reason,
        common_analyses=tuple(CachedAnalysis(analysis_revision=pipeline.analysis_revision, analysis=a)
                              for a in batch.common_analyses),
        cache_hits=batch.cache_hits,
    )
