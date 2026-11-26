import pytest
from pydantic import ValidationError
from app.schemas.dialogue import DialogueRequest, SearchPlan, DialogueInterpretation, ConfirmedPreferences
from app.dialogue.workflow import BasicDialogueRunner, LangGraphDialogueRunner


class Interpreter:
    def __init__(self, answer):
        self.answer = answer
    def interpret(self, request):
        return self.answer


@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_current_search_is_read_only_plan(runner):
    plan = SearchPlan(mode="search", groups=[["AI","인턴"],["현장실습"]])
    result = runner(Interpreter(DialogueInterpretation(decision="no_change",
        assistant_message="관련 공지를 찾아볼게요.", search_plan=plan))).run(
        DialogueRequest(message="AI 인턴이랑 현장실습 공지 찾아줘",preference_version=0,notice_search_enabled=True))
    assert result.search_plan == plan
    assert not result.proposed_changes


@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_mixed_search_and_proposal_keeps_both(runner):
    result = runner(Interpreter(DialogueInterpretation(decision="propose",
        assistant_message="저장할지 확인해 주세요.",
        proposed_changes=[{"operation":"add","condition":{"polarity":"include","text":"AI 인턴"}}],
        search_plan=SearchPlan(mode="search",groups=[["AI","인턴"]])))).run(
        DialogueRequest(message="AI 인턴 받고 싶어",preference_version=0,notice_search_enabled=True))
    assert result.search_plan is not None and result.decision=="propose"


@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_forged_reference_and_disabled_search_never_execute(runner):
    answer = DialogueInterpretation(decision="no_change",assistant_message="확인해 볼게요.",
        search_plan=SearchPlan(mode="details",notice_ids=["9"]))
    r = runner(Interpreter(answer))
    denied = r.run(DialogueRequest(message="그 공지 내용",preference_version=0,
                         notice_search_enabled=True,recent_notice_ids=["1"]))
    assert denied.decision=="ask" and denied.search_plan is None
    disabled = r.run(DialogueRequest(message="그 공지 내용",preference_version=0))
    assert disabled.search_plan is None


@pytest.mark.parametrize("args", [
    {"mode":"search","groups":[]},
    {"mode":"search","groups":[["AI"]],"notice_ids":["1"]},
    {"mode":"details","notice_ids":["-1"]},
    {"mode":"refine","groups":[[" "]]},
    {"mode":"search","groups":[["a\nb"]]},
])
def test_invalid_plan(args):
    with pytest.raises(ValidationError):
        SearchPlan(**args)

def test_date_only_and_saved_recommendation_routes():
    assert SearchPlan(mode="search",posted_from="2026-11-23",posted_to="2026-11-27").posted_from.isoformat()=="2026-11-23"
    assert SearchPlan(mode="current").groups==[]
    assert SearchPlan(mode="history").notice_ids==[]
    with pytest.raises(ValidationError):
        SearchPlan(mode="history",notice_ids=["1"])
    with pytest.raises(ValidationError):
        SearchPlan(mode="search",posted_from="2026-11-27",posted_to="2026-11-23")


@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_history_query_does_not_require_recent_references(runner):
    r=runner(Interpreter(DialogueInterpretation(decision="no_change",assistant_message="기록을 조회할게요.",
        search_plan=SearchPlan(mode="history"))))
    response=r.run(DialogueRequest(message="과거 추천 기록 보여줘",preference_version=1,notice_search_enabled=True))
    assert response.search_plan.mode=="history"
