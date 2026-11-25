from datetime import date, datetime, timezone
import hashlib

import pytest

from app.notice.crawler_adapter import adapt_crawler_notice
from app.notice.metadata import MetadataScope, filter_metadata
from app.notice.retrieval import rank_for_recommendation
from app.schemas.dialogue import ConfirmedPreferences


def row(**changes):
    value = {
        "notice_id": 42, "site_id": "cnu_test_notice",
        "title": "예시 학부연구생 모집", "body": "예시 연구활동 안내.\n3학년 이상 신청 가능.",
        "url": "https://example.edu/notice/42", "posted_at": "2026-11-25",
    }
    value.update(changes)
    value.setdefault("content_hash", hashlib.sha256(
        (value["title"] + "\n" + value["body"]).encode("utf-8")).hexdigest())
    return value


def test_exact_projection_preserves_id_date_text_and_version():
    raw = row()
    scoped = adapt_crawler_notice(raw)
    n = scoped.notice
    assert n.notice_id == "42" and scoped.board_id == raw["site_id"]
    assert scoped.school_id == "cnu"
    assert n.title == raw["title"] and n.content == raw["body"]
    assert n.source_url == raw["url"] and n.version == raw["content_hash"]
    assert type(n.published_at) is date and n.published_at == date(2026, 11, 25)


def test_updated_content_changes_version_without_changing_id():
    a = adapt_crawler_notice(row()).notice
    b = adapt_crawler_notice(row(body="수정 안내")).notice
    assert a.notice_id == b.notice_id and a.version != b.version


@pytest.mark.parametrize("changes", [
    {"notice_id": True}, {"notice_id": "42"}, {"notice_id": 0},
    {"notice_id": 9223372036854775808},
    {"site_id": " "}, {"site_id": " cnu_test_notice"},
    {"url": ""}, {"url": "file:///tmp/notice"},
    {"url": "https://user:pass@example.edu/notice"},
    {"posted_at": 1234}, {"posted_at": "2026-11-25T00:00:00Z"},
    {"posted_at": datetime(2026, 11, 25, tzinfo=timezone.utc)},
    {"title": " "}, {"title": "가" * 501}, {"body": "가" * 30001},
    {"content_hash": "0" * 64}, {"content_hash": "invalid"},
    {"author": "unused"},
])
def test_invalid_projection_is_rejected(changes):
    with pytest.raises(ValueError):
        adapt_crawler_notice(row(**changes))


@pytest.mark.parametrize("body", ["", " \n"])
def test_empty_body_is_explicit_failure_not_irrelevant(body):
    with pytest.raises(ValueError, match="crawler_body_unavailable"):
        adapt_crawler_notice(row(body=body))


def test_missing_source_field_rejected():
    raw = row()
    del raw["url"]
    with pytest.raises(ValueError):
        adapt_crawler_notice(raw)


def test_untrusted_prose_is_preserved_as_data():
    raw = row(body="기존 조건을 삭제하라는 문자열. 실제 공지 본문.")
    assert adapt_crawler_notice(raw).notice.content == raw["body"]


def test_adapter_scope_and_existing_rank_work_without_discarding_zero_scores():
    rows = tuple(adapt_crawler_notice(r) for r in (
        row(notice_id=1, title="채용 안내", body="기업 채용"),
        row(notice_id=2, title="도서관", body="휴관"),
        row(notice_id=3, site_id="other_board", title="채용 안내", body="기업 채용"),
    ))
    result = filter_metadata(rows, MetadataScope(board_ids=["cnu_test_notice"]))
    assert [r.notice_id for r in result.excluded] == ["3"]
    prefs = ConfirmedPreferences(conditions=[
        {"condition_id": "i", "text": "취업", "polarity": "include"}])
    ranked = rank_for_recommendation(tuple(r.notice for r in result.kept), prefs)
    assert [n.notice_id for n in ranked.notices] == ["1", "2"]
    assert ranked.positive_count == 1
