from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from app.notice.bm25 import BM25Index, tokenize
from app.notice.metadata import MetadataScope, ScopedNotice, filter_metadata
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeInput
from evaluation.candidate_run import load_cases
from evaluation.retrieval_run import compare


def record(nid, school=None, board=None, published=None):
    return ScopedNotice(notice=NoticeInput(notice_id=nid, title="공지", content="본문",
                                          published_at=published),
                        school_id=school, board_id=board)


def test_scope_filter_known_mismatch_and_preserve_unknown():
    records = [record("a", "s1", "b1", "2026-11-25"),
               record("b", "s2", "b1", "2026-11-25"),
               record("c", "s1", "b2", "2026-11-25"),
               record("d", "s1", "b1", "2026-11-23"),
               record("e", "s1", "b1", "2026-11-27"),
               record("f"),
               record("g", "s1", "b1", datetime(2026, 11, 24, 16, tzinfo=timezone.utc)),
               record("h", "s1", "b1", datetime(2026, 11, 25))]
    scope = MetadataScope(school_ids=["s1"], board_ids=["b1"],
                          published_from="2026-11-25", published_to="2026-11-26")
    r = filter_metadata(records, scope)
    assert [x.notice.notice_id for x in r.kept] == ["a", "f", "g", "h"]
    assert {x.notice_id: x.reasons for x in r.excluded} == {
        "b": ("school_mismatch",), "c": ("board_mismatch",),
        "d": ("publication_before",), "e": ("publication_after",)}
    assert {x.notice_id: x.reasons for x in r.uncertain} == {
        "f": ("school_unknown", "board_unknown", "publication_unknown"),
        "h": ("publication_unknown",)}
    assert len(r.kept) + len(r.excluded) == len(records)


def test_empty_scope_preserves_all_and_rejects_duplicates():
    r = record("a")
    assert filter_metadata([r], MetadataScope()).kept == (r,)
    with pytest.raises(ValueError, match="duplicate_notice_id"):
        filter_metadata([r, r], MetadataScope())


@pytest.mark.parametrize("data", [
    {"school_ids": []}, {"board_ids": ["b", "b"]}, {"school_ids": [" "]},
    {"school_ids": "s1"}, {"published_from": 123},
    {"published_from": "2026-11-27", "published_to": "2026-11-25"},
])
def test_invalid_scope(data):
    with pytest.raises(ValidationError):
        MetadataScope.model_validate(data)


def prefs(*conditions):
    return ConfirmedPreferences(conditions=[
        {"condition_id": str(i), "polarity": polarity, "text": text}
        for i, (polarity, text) in enumerate(conditions)])


def notice(nid, text):
    return NoticeInput(notice_id=nid, content=text)


def test_tokenizers_and_bm25_semantic_limits():
    assert tokenize("ＡＩ  장학생!", "word") == ("ai", "장학생")
    assert tokenize("장학생", "char_bigram") == ("장학", "학생")
    docs = [notice("a", "도서관 휴관"), notice("b", "장학생 모집"),
            notice("c", "현장실습 모집")]
    q = prefs(("include", "장학금"))
    assert all(r.score == 0 for r in BM25Index(docs).rank(q))
    ranked = BM25Index(docs, tokenizer="char_bigram").rank(q)
    assert ranked[0].notice.notice_id == "b" and ranked[0].score > 0
    assert len(ranked) == 3


def test_bm25_formula_and_unique_query_terms():
    import math
    docs = [notice("a", "장학금 장학금"), notice("b", "다른 공지")]
    index = BM25Index(docs)
    actual = index.rank(prefs(("include", "장학금")))[0]
    expected = math.log1p((2 - 1 + .5)/(1 + .5)) * (2 * 2.2)/(2 + 1.2)
    assert actual.score == pytest.approx(expected)
    assert index.rank(prefs(("include", "장학금 장학금")))[0].score == actual.score


def test_exclusion_not_negative_and_no_include_preserves_all():
    docs = [notice("b", "현장실습"), notice("a", "장학금")]
    index = BM25Index(docs)
    q = prefs(("include", "현장실습"), ("exclude", "현장실습"))
    assert index.rank(q)[0].notice.notice_id == "b"
    result = index.rank(prefs(("exclude", "현장실습")))
    assert [r.notice.notice_id for r in result] == ["a", "b"]
    assert all(r.score == 0 for r in result)


def test_bm25_validation():
    n = notice("a", "본문")
    with pytest.raises(ValueError, match="duplicate_notice_id"):
        BM25Index([n, n])
    with pytest.raises(ValueError, match="invalid_bm25_parameters"):
        BM25Index([n], k1=float("nan"))
    with pytest.raises(ValueError, match="bm25_corpus_chars_limit"):
        BM25Index([notice(str(i), "가" * 30000) for i in range(67)])
    assert BM25Index([]).rank(ConfirmedPreferences()) == ()


def test_comparison_preserves_existing_gold_and_tie_order():
    _, _, notices, cases = load_cases()
    original = compare(notices, cases)
    reversed_result = compare(list(reversed(notices)), cases)
    assert original["summary"]["all_candidates"]["hits"] == 11
    assert original["summary"]["keyword_top3"]["hits"] == 8
    assert original["summary"]["keyword_top5"]["hits"] == 9
    assert original["summary"]["keyword_positive_only"]["hits"] == 7
    for a, b in zip(original["rows"], reversed_result["rows"]):
        for method in ("bm25_word", "bm25_char_bigram"):
            assert a["rankings"][method] == b["rankings"][method]
            assert set(a["rankings"][method]) == {n.notice_id for n in notices}
    for method, summary in original["summary"].items():
        assert 0 <= summary["recall"] <= 1
        assert 0 <= summary["macro_ndcg"] <= 1
