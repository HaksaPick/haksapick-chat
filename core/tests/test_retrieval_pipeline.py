import pytest

from app.notice.retrieval import DEFAULT_RETRIEVAL, rank_for_recommendation
from app.notice.pipeline import RecommendationPipeline
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeInput
from test_recommendation_pipeline import Common, Personal, run, notice


def prefs(text="취업", polarity="include"):
    return ConfirmedPreferences(conditions=[
        {"condition_id": "i", "text": text, "polarity": polarity}])


def doc(cid, text):
    return NoticeInput(notice_id=cid, content=text)


def test_default_and_switchable_rank_preserve_all_candidates():
    docs = (doc("a", "도서관 휴관"), doc("b", "기업 채용"), doc("c", "취업"))
    p = prefs()
    baseline = rank_for_recommendation(docs, p, strategy="keyword")
    bm25 = rank_for_recommendation(docs, p, strategy="bm25_bigram")
    expanded = rank_for_recommendation(docs, p)
    assert expanded.used == DEFAULT_RETRIEVAL
    assert baseline.positive_count == bm25.positive_count == 1
    assert expanded.positive_count == 2
    assert [n.notice_id for n in expanded.notices][-1] == "a"
    assert {n.notice_id for n in expanded.notices} == {"a", "b", "c"}
    assert expanded == rank_for_recommendation(tuple(reversed(docs)), p)
    assert p.conditions[0].text == "취업"


@pytest.mark.parametrize("p", [ConfirmedPreferences(), prefs("취업", "exclude")])
def test_no_include_never_discards(p):
    docs = (doc("a", "취업"), doc("b", "도서관"))
    result = rank_for_recommendation(docs, p)
    assert result.positive_count == 0
    assert set(n.notice_id for n in result.notices) == {"a", "b"}


def test_invalid_strategy_and_duplicate_conditions_fail():
    docs = (doc("a", "취업"),)
    with pytest.raises(ValueError, match="invalid_retrieval_strategy"):
        rank_for_recommendation(docs, prefs(), strategy="invalid")
    p = prefs()
    p.conditions.append(p.conditions[0])
    with pytest.raises(ValueError, match="duplicate_condition_id"):
        rank_for_recommendation(docs, p)


def test_corpus_cap_fallback_is_explicit_and_lossless(monkeypatch):
    monkeypatch.setattr("app.notice.retrieval.MAX_CORPUS_CHARS", 1)
    docs = (doc("a", "도서관"), doc("b", "취업"))
    result = rank_for_recommendation(docs, prefs())
    assert result.requested == DEFAULT_RETRIEVAL
    assert result.used == "keyword" and result.fallback_reason == "corpus_chars_limit"
    assert [n.notice_id for n in result.notices] == ["b", "a"]


@pytest.mark.parametrize("engine", ["basic", "langgraph"])
@pytest.mark.parametrize("strategy", ["keyword", "bm25_bigram", "bm25_dictionary_bigram"])
def test_pipeline_rank_switch_retains_original_conditions_and_all_outcomes(engine, strategy):
    common, personal = Common(), Personal()
    seen = []
    interpret = personal.interpret
    def capture(req):
        seen.append(req.confirmed_preferences.model_dump())
        return interpret(req)
    personal.interpret = capture
    p = RecommendationPipeline(common, personal, analysis_revision="test-v1",
                               engine=engine, retrieval_strategy=strategy)
    from test_recommendation_policy import inputs
    original = inputs().confirmed_preferences.model_copy(deep=True)
    original.conditions[0].text = "인턴십"
    result = run(p, [notice("a"), notice("b")], confirmed_preferences=original)
    assert result.total == 2 and len(common.calls) == 2 and len(seen) == 2
    assert all(s == original.model_dump() for s in seen)
    assert result.retrieval_requested == result.retrieval_used == strategy
    assert result.retrieval_fallback_reason is None
    assert {r.notice_id for r in result.results} | {f.notice_id for f in result.failures} == {"a", "b"}


def test_pipeline_default_prioritizes_alias_hits_before_zero_score():
    common, personal = Common(), Personal()
    p = RecommendationPipeline(common, personal, analysis_revision="test-v1", engine="basic")
    # Only test ordering here; mock analysis may reject source evidence on changed text.
    hit = notice("z").model_copy(update={"content": notice().content + "\n기업 채용"})
    miss = notice("a")
    result = run(p, [miss, hit], confirmed_preferences=prefs())
    assert common.calls == ["z", "a"]
    assert result.total == 2
    assert result.retrieval_used == DEFAULT_RETRIEVAL
    assert result.retrieval_positive_count == 1
