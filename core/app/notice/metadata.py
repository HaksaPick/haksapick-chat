"""Explicit B-internal retrieval scope; not an authorization or A/DB contract."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.notice import NoticeInput, NoticeModel

MAX_INDEX_NOTICES = 5000
KST = timezone(timedelta(hours=9))
ScopeReason = Literal["school_mismatch", "board_mismatch", "publication_before",
                      "publication_after", "school_unknown", "board_unknown",
                      "publication_unknown"]


def _identifier(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 128:
        raise ValueError("invalid_metadata_identifier")
    return value


class ScopedNotice(NoticeModel):
    # Metadata is provided by the trusted ingestion adapter, not inferred from
    # notice prose or a hostname. Authorization precedes this filter.
    notice: NoticeInput
    school_id: str | None = None
    board_id: str | None = None

    @field_validator("school_id", "board_id", mode="before")
    @classmethod
    def validate_identifier(cls, value):
        return None if value is None else _identifier(value)


class MetadataScope(NoticeModel):
    school_ids: tuple[str, ...] | None = Field(default=None, min_length=1, max_length=100)
    board_ids: tuple[str, ...] | None = Field(default=None, min_length=1, max_length=100)
    published_from: date | None = None
    published_to: date | None = None

    @field_validator("school_ids", "board_ids", mode="before")
    @classmethod
    def validate_ids(cls, value):
        if value is None:
            return None
        if not isinstance(value, (tuple, list)) or not value:
            raise ValueError("invalid_metadata_scope_ids")
        ids = tuple(_identifier(item) for item in value)
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate_metadata_scope_id")
        return ids

    @field_validator("published_from", "published_to", mode="before")
    @classmethod
    def validate_date(cls, value):
        if value is not None and not (type(value) is date or
                (isinstance(value, str) and len(value) == 10 and
                 value[4] == "-" and value[7] == "-")):
            raise ValueError("metadata_scope_date_required")
        return value

    @model_validator(mode="after")
    def validate_range(self):
        if self.published_from and self.published_to and self.published_from > self.published_to:
            raise ValueError("invalid_publication_range")
        return self


@dataclass(frozen=True)
class ScopeDecision:
    notice_id: str
    reasons: tuple[ScopeReason, ...]


@dataclass(frozen=True)
class MetadataSelection:
    kept: tuple[ScopedNotice, ...]
    excluded: tuple[ScopeDecision, ...]
    uncertain: tuple[ScopeDecision, ...]


def _publication_date(value):
    if isinstance(value, datetime):
        return value.astimezone(KST).date() if value.utcoffset() is not None else None
    return value


def filter_metadata(records: list[ScopedNotice] | tuple[ScopedNotice, ...],
                    scope: MetadataScope) -> MetadataSelection:
    if not isinstance(records, (list, tuple)) or len(records) > MAX_INDEX_NOTICES:
        raise ValueError("metadata_corpus_limit")
    scope = MetadataScope.model_validate(scope)
    validated = tuple(ScopedNotice.model_validate(r) for r in records)
    ids = [r.notice.notice_id for r in validated]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate_notice_id")
    kept, excluded, uncertain = [], [], []
    for record in validated:
        mismatches, unknown = [], []
        for field, allowed in (("school", scope.school_ids), ("board", scope.board_ids)):
            if allowed is not None:
                value = getattr(record, field + "_id")
                if value is None:
                    unknown.append(field + "_unknown")
                elif value not in allowed:
                    mismatches.append(field + "_mismatch")
        if scope.published_from is not None or scope.published_to is not None:
            published = _publication_date(record.notice.published_at)
            if published is None:
                unknown.append("publication_unknown")
            else:
                if scope.published_from is not None and published < scope.published_from:
                    mismatches.append("publication_before")
                if scope.published_to is not None and published > scope.published_to:
                    mismatches.append("publication_after")
        if mismatches:
            excluded.append(ScopeDecision(record.notice.notice_id, tuple(mismatches + unknown)))
        else:
            kept.append(record)
            if unknown:
                uncertain.append(ScopeDecision(record.notice.notice_id, tuple(unknown)))
    return MetadataSelection(tuple(kept), tuple(excluded), tuple(uncertain))
