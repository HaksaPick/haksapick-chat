import pytest

from app.notice.bm25 import BM25Index
from app.notice.query_expansion import QueryExpansion, dictionary_expand
from app.notice.tfidf import TfidfIndex
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeInput
from evaluation.retrieval_public_run import load_public, evaluate_public


def prefs(text, polarity="include"):
    return ConfirmedPreferences(conditions=[
        {"condition_id": "a", "text": text, "polarity": polarity}])


def doc(nid, content):
    return NoticeInput(notice_id=nid, content=content)


def test_dictionary_no_mutation_no_recursive_expansion():
    original = prefs("취업")
    before = original.model_dump()
    plan = dictionary_expand(original)
    assert original.model_dump() == before
    assert "채용" in plan[0].aliases
    assert plan[0].original_text == "취업"
    assert len(plan[0].aliases) <= 8
    assert dictionary_expand(prefs("취업", "exclude")) == ()


def test_alias_bm25_recovers_no_lexical_hit_without_changing_original():
    p = prefs("취업")
    index = BM25Index([doc("a", "공채 채용"), doc("b", "도서관")], tokenizer="word")
    assert all(r.score == 0 for r in index.rank(p))
    ranked = index.rank(p, expansions=dictionary_expand(p))
    assert ranked[0].notice.notice_id == "a" and ranked[0].score > 0
    assert ranked[1].score == 0
    assert all(r.score == 0 for r in index.rank(p))


def test_stale_or_exclusion_expansions_rejected():
    index = BM25Index([doc("a", "채용")])
    plan = dictionary_expand(prefs("취업"))
    for p in (prefs("졸업"), prefs("취업", "exclude")):
        with pytest.raises(ValueError):
            index.rank(p, expansions=plan)
    with pytest.raises(ValueError):
        index.rank(prefs("취업"), expansions=(QueryExpansion(
            condition_id="unknown", original_text="취업", aliases=("채용",)),))


def test_alias_max_not_sum_and_original_scores_preserved():
    p = prefs("장학금")
    index = BM25Index([doc("a", "장학금 장학생"), doc("b", "장학생")])
    before = {r.notice.notice_id: r.score for r in index.rank(p)}
    after = {r.notice.notice_id: r.score for r in index.rank(p, expansions=dictionary_expand(p))}
    assert all(after[k] >= v for k, v in before.items())
    assert after["b"] > 0


@pytest.mark.parametrize("mode", ["word", "char_bigram"])
def test_tfidf_cosine_and_zero_candidates(mode):
    docs = [doc("b", "장학금 신청"), doc("a", "도서관")]
    index = TfidfIndex(docs, tokenizer=mode)
    ranked = index.rank(prefs("장학금 신청"))
    assert ranked[0].notice.notice_id == "b"
    assert ranked[0].score == pytest.approx(1.0)
    assert ranked[1].score == 0
    assert all(r.score == 0 for r in index.rank(prefs("장학금", "exclude")))
    assert [r.notice.notice_id for r in ranked] == [
        r.notice.notice_id for r in TfidfIndex(list(reversed(docs)), tokenizer=mode).rank(prefs("장학금 신청"))]


def test_extended_comparison_preserves_baselines_and_corpus():
    _, records, cases = load_public("development")
    plain = evaluate_public(records, cases)
    expanded = evaluate_public(records, cases, extended=True)
    for order in ("original", "reversed"):
        for key, value in plain[order]["summary"].items():
            assert expanded[order]["summary"][key] == value
        for row in expanded[order]["rows"]:
            for mode in ("bm25_dictionary_word", "bm25_dictionary_char_bigram",
                         "tfidf_word", "tfidf_char_bigram"):
                assert len(row["rankings"][mode]) == len(records)
    for a, b in zip(expanded["original"]["rows"], expanded["reversed"]["rows"]):
        for mode in ("bm25_dictionary_word", "bm25_dictionary_char_bigram",
                     "tfidf_word", "tfidf_char_bigram"):
            assert a["rankings"][mode] == b["rankings"][mode]
