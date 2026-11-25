from evaluation.retrieval_public_run import load_public, evaluate_public
from evaluation.retrieval_run import metrics


def test_public_fixture_disjoint_queries_and_real_source_metadata():
    sha, records, dev = load_public("development")
    sha2, records2, holdout = load_public("holdout")
    assert sha == sha2 and records == records2
    assert len(records) == 21
    assert len(dev) == 8 and len(holdout) == 7
    assert not {c["case_id"] for c in dev} & {c["case_id"] for c in holdout}
    assert {r.board_id for r in records} == {"general", "geo"}
    assert all(r.notice.source_url.startswith(("https://geo.cnu.ac.kr/", "https://plus.cnu.ac.kr/"))
               for r in records)


def test_public_baseline_measures_no_match_and_does_not_drop_documents():
    for split in ("development", "holdout"):
        _, records, cases = load_public(split)
        result = evaluate_public(records, cases)
        for order in ("original", "reversed"):
            summary = result[order]["summary"]
            assert summary["all_candidates"]["recall"] == 1
            assert summary["all_candidates"]["selected"] == len(records) * len(cases)
            assert summary["all_candidates"]["no_match_cases"] == 1
            assert summary["all_candidates"]["no_match_correct_empty"] == 0
            assert summary["all_candidates"]["no_match_selected"] == len(records)
            assert all(0 <= r["macro_ndcg"] <= 1 for r in summary.values())


def test_no_match_metric_not_fake_recall():
    assert metrics([], set())["recall"] is None
    assert metrics(["a"], set())["ndcg"] is None
    assert metrics(["a"], set())["precision"] == 0


def test_positive_gold_empty_retrieval_is_zero_ndcg():
    result = metrics([], {"a"})
    assert result["recall"] == 0.0
    assert result["ndcg"] == 0.0
    assert result["precision"] is None
    assert result["missed"] == ["a"]


def test_macro_ndcg_includes_missed_positive_queries_but_not_no_match():
    from app.schemas.notice import NoticeInput
    from evaluation.retrieval_run import compare

    notices = [NoticeInput(notice_id="a", title="장학금", content="신청 안내")]
    cases = [
        {"case_id": "hit", "conditions": [{"condition_id": "i", "text": "장학금", "polarity": "include"}],
         "relevant_notice_ids": ["a"]},
        {"case_id": "miss", "conditions": [{"condition_id": "i", "text": "인턴십", "polarity": "include"}],
         "relevant_notice_ids": ["a"]},
        {"case_id": "negative", "conditions": [{"condition_id": "i", "text": "주차권", "polarity": "include"}],
         "relevant_notice_ids": []},
    ]
    result = compare(notices, cases)
    for method in ("keyword", "bm25_word", "bm25_char_bigram"):
        row = result["summary"][method + "_positive_only"]
        assert row["macro_ndcg"] == 0.5
        assert row["recall"] == 0.5
        assert row["no_match_correct_empty"] == 1
