import pytest

from app.schemas.notice import NoticeInput
from evaluation.candidate_run import evaluate, load_cases


def test_candidate_dataset_is_valid_and_retains_all():
    _, _, notices, cases = load_cases()
    assert len(notices) == 14
    assert len(cases) == 10
    for data in (notices, list(reversed(notices))):
        report = evaluate(data, cases)
        full = report["summary"]["all_candidates"]
        assert full["hits"] == full["expected"] == 11
        assert full["selected"] == 140
        assert full["recall"] == 1
        assert report["summary"]["literal_only"]["recall"] < 1


def test_miss_and_exclusion_hint_are_measured_not_removed():
    data = [
        NoticeInput(notice_id="a", title="다른 공지", content="본문"),
        NoticeInput(notice_id="b", title="장학생 모집", content="신청서 제출"),
        NoticeInput(notice_id="c", title="장학금 공지", content="본문"),
    ]
    cases = [{"case_id": "example", "relevant_notice_ids": ["b", "c"],
              "conditions": [{"condition_id": "i", "polarity": "include", "text": "장학금"},
                             {"condition_id": "e", "polarity": "exclude", "strength": "required",
                              "text": "신청서"}]}]
    r = evaluate(data, cases)
    row = r["rows"][0]
    assert row["ranked_notice_ids"] == ["c", "a", "b"]
    assert row["exclude_hint_ids"] == ["b"]
    assert row["modes"]["literal_only"] == {"hits": 1, "selected": 1, "missed": ["b"]}
    assert r["summary"]["literal_only"]["recall"] == .5
    assert r["summary"]["all_candidates"]["recall"] == 1


def test_zero_literal_matches_are_not_a_successful_filter():
    data = [NoticeInput(notice_id="a", title="학위논문 제출", content="본문")]
    cases = [{"case_id": "example", "relevant_notice_ids": ["a"],
              "conditions": [{"condition_id": "i", "polarity": "include", "text": "졸업 절차"}]}]
    result = evaluate(data, cases)["summary"]["literal_only"]
    assert result["recall"] == 0
    assert result["precision"] is None


def test_duplicate_notice_ids_are_rejected():
    n = NoticeInput(notice_id="a", content="본문")
    with pytest.raises(ValueError, match="duplicate_notice_id"):
        evaluate([n, n], [{"case_id": "x", "relevant_notice_ids": ["a"], "conditions": []}])
