import pytest

from app.notice.candidates import MAX_CANDIDATES, rank_candidates
from app.schemas.dialogue import ConfirmedCondition, ConfirmedPreferences
from app.schemas.notice import NoticeInput


def condition(cid, text, polarity="include", strength="preferred", scope="notices"):
    return ConfirmedCondition(condition_id=cid, text=text, polarity=polarity,
                              strength=strength, scope=scope)


def notice(nid, title, content="본문"):
    return NoticeInput(notice_id=nid, title=title, content=content)


def test_rank_preserves_unmatched_and_excluded_candidates():
    prefs = ConfirmedPreferences(conditions=[
        condition("i", "현장실습"), condition("e", "외부", "exclude", "required"),
        condition("r", "학부생", strength="required"),
    ])
    data = [notice("a", "인턴 프로그램"), notice("b", "외부 현장실습", "학부생 지원"),
            notice("c", "연구실 안전교육 이수 안내", "반드시 수료증 제출")]
    original = prefs.model_dump()
    ranked = rank_candidates(data, prefs)
    assert [c.notice.notice_id for c in ranked] == ["b", "a", "c"]
    assert ranked[0].include_matches == ("i", "r")
    assert ranked[0].exclude_matches == ("e",)
    assert not ranked[1].include_matches and not ranked[2].include_matches
    assert prefs.model_dump() == original


def test_empty_conditions_keep_all_in_order():
    data = [notice("b", "제출 안내"), notice("a", "모집")]
    assert [c.notice.notice_id for c in rank_candidates(data, ConfirmedPreferences())] == ["b", "a"]
    assert rank_candidates([], ConfirmedPreferences()) == ()


def test_normalization_and_non_notice_scope():
    data = [notice("a", "ＡＩ  특강", "학부생"), notice("b", "기타")]
    prefs = ConfirmedPreferences(conditions=[condition("i", "ai 특강"),
        condition("ignored", "학부생", scope="other")])
    result = rank_candidates(data, prefs)
    assert result[0].include_matches == ("i",)
    assert len(result) == 2


@pytest.mark.parametrize("data,prefs,error", [
    ([notice("a", "모집"), notice("a", "수정 공지")], ConfirmedPreferences(), "duplicate_notice_id"),
    ([notice("a", "모집")], ConfirmedPreferences(conditions=[condition("i", "모집"),
        condition("i", "안내")]), "duplicate_condition_id"),
    ([notice("a", "모집")], ConfirmedPreferences(conditions=[condition("i", "  ")]),
     "blank_candidate_condition"),
    ([notice(str(i), "모집") for i in range(MAX_CANDIDATES + 1)],
     ConfirmedPreferences(), "candidate_batch_limit"),
])
def test_invalid_batches_fail_explicitly(data, prefs, error):
    with pytest.raises(ValueError, match=error):
        rank_candidates(data, prefs)
