"""Read-only adapter for A's CNU notices projection, pinned to its source schema.

Backend must fetch authorized rows. This module never connects to a DB, fetches
URLs, resolves users, or grants access. A projected row with insufficient text
is an explicit input failure, not a negative relevance judgment.
"""
from __future__ import annotations

from datetime import date
import hashlib
import re

from pydantic import Field, field_validator

from app.notice.adapters import adapt_notice
from app.notice.metadata import ScopedNotice
from app.schemas.notice import NoticeModel


class CrawlerNoticeProjection(NoticeModel):
    # The seven columns selected from public.notices; no author/user data needed.
    notice_id: int = Field(strict=True, ge=1, le=9223372036854775807)
    site_id: str = Field(strict=True, min_length=1, max_length=128)
    title: str = Field(strict=True, min_length=1, max_length=500)
    body: str = Field(strict=True, max_length=30000)
    url: str = Field(strict=True, min_length=1, max_length=2000)
    posted_at: date
    content_hash: str = Field(strict=True, pattern=r"^[0-9a-f]{64}$")

    @field_validator("site_id", "title", "url")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("blank_crawler_field")
        return value

    @field_validator("posted_at", mode="before")
    @classmethod
    def calendar_date(cls, value):
        if type(value) is date or (
            isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
        ):
            return value
        raise ValueError("crawler_posted_at_date_required")


def adapt_crawler_notice(raw: CrawlerNoticeProjection | dict) -> ScopedNotice:
    row = CrawlerNoticeProjection.model_validate(raw)
    # A crawler.py: SHA256 of exact title + newline + body, not B's content digest.
    expected = hashlib.sha256(f"{row.title}\n{row.body}".encode("utf-8")).hexdigest()
    if expected != row.content_hash:
        raise ValueError("crawler_content_hash_mismatch")
    if not row.body.strip():
        raise ValueError("crawler_body_unavailable")
    notice = adapt_notice(notice_id=str(row.notice_id), title=row.title, content=row.body,
                          source_url=row.url, published_at=row.posted_at,
                          version=row.content_hash)
    # This adapter is specifically for the CNU crawler. Do not infer from prose/URL.
    return ScopedNotice(notice=notice, school_id="cnu", board_id=row.site_id)
