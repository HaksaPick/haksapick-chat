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

@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
@pytest.mark.parametrize(("message","ids","mode","groups","selected"), [
    ("그중 대전만 보여줘", ["900004","900005"], "refine", [["대전"]], []),
    ("그 중 서울 지역 공지만 보여줘", ["1","2"], "refine", [["서울"]], []),
    ("공지 ID 900004의 원문을 자세히 보여줘.", ["900004","900005"], "details", [], ["900004"]),
    ("이 공지 자세히 보기", ["900004"], "details", [], ["900004"]),
    ("최근 장학금 공지도 찾아줘", [], "search", [["장학금"]], []),
])
def test_explicit_read_only_search_never_depends_on_provider(runner,message,ids,mode,groups,selected):
    class UnexpectedProvider:
        def interpret(self, request):
            pytest.fail("explicit search should use the validated read-only route")
    result = runner(UnexpectedProvider()).run(DialogueRequest(message=message,
        preference_version=0,notice_search_enabled=True,recent_notice_ids=ids))
    assert result.decision=="no_change" and not result.proposed_changes
    assert result.search_plan.mode==mode
    assert result.search_plan.groups==groups and result.search_plan.notice_ids==selected

@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_explicit_unknown_id_does_not_expand_scope(runner):
    result=runner(Interpreter(None)).run(DialogueRequest(message="공지 ID 99의 원문을 자세히 보여줘.",
        preference_version=0,notice_search_enabled=True,recent_notice_ids=["1"]))
    assert result.decision=="ask" and result.search_plan is None

def test_mixed_lookup_does_not_bypass_interpreter():
    from app.dialogue.notice_intent import route_grounded_search
    assert route_grounded_search(DialogueRequest(message="최근 장학금 공지도 찾아줘 그리고 앞으로도 받아볼래",
        preference_version=0,notice_search_enabled=True)) is None

@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_pending_receive_ack_keeps_existing_proposal(runner):
    result=runner(Interpreter(None)).run(DialogueRequest(message="앞으로도 이런 공지를 받고 싶어",
        preference_version=0,notice_search_enabled=True,pending_proposal={"proposal_id":"pending",
        "base_preference_version":0,"operations":[{"operation":"add","condition":{"polarity":"include","text":"AI 인턴"}}]}))
    assert result.decision=="no_change" and not result.proposed_changes


@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
@pytest.mark.parametrize(("message","groups"), [
    ("무료로 참여할 수 있는 필라테스 강좌가 있을까?", [["필라테스","무료"]]),
    ("테니스장 예약은 어떻게 하지?", [["테니스장","예약"]]),
    ("학교에서 할 수 있는 단기 아르바이트 있나?", [["근로"],["아르바이트"],["시간제","채용"]]),
])
def test_provider_campus_notice_plans_survive_guard(runner,message,groups):
    from app.schemas.model_dialogue import ModelInterpretation
    answer=ModelInterpretation(topic="academic",decision="no_change",assistant_message="공지 원문을 확인해 볼게요.",
        search_plan=SearchPlan(mode="search",groups=groups))
    result=runner(Interpreter(answer)).run(DialogueRequest(message=message,preference_version=0,notice_search_enabled=True))
    assert result.search_plan == answer.search_plan
    assert result.decision=="no_change" and not result.proposed_changes

@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_broader_scope_does_not_allow_unrelated_provider_output(runner):
    from app.schemas.model_dialogue import ModelInterpretation
    from app.guardrails.output import SAFE_MESSAGE
    answer=ModelInterpretation(topic="out_of_scope",decision="no_change",assistant_message="운동 자세를 설명할게요.")
    result=runner(Interpreter(answer)).run(DialogueRequest(message="필라테스 자세를 가르쳐 줘",preference_version=0,notice_search_enabled=True))
    assert result.assistant_message==SAFE_MESSAGE and result.search_plan is None
