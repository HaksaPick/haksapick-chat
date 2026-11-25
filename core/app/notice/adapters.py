"""Explicit field mapping from A-owned raw data (development contract only)."""
from datetime import date, datetime
from app.schemas.notice import NoticeInput


def adapt_notice(*, notice_id: str, content: str, title: str | None = None,
                 source_url: str | None = None, published_at: str | date | datetime | None = None,
                 version: str | None = None) -> NoticeInput:
    # No guessed column names, no scraping or fetching, no silent truncation.
    return NoticeInput(notice_id=notice_id, title=title, content=content,
                       source_url=source_url, published_at=published_at, version=version)
