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
@pytest.mark.parametrize("ids,selected,allowed", [
    (["1", "2"], [], True),
    ([], [], False),
    (["1", "2"], ["99"], False),
])
def test_eligibility_only_refinement_stays_within_recent_sources(runner, ids, selected, allowed):
    plan = SearchPlan(mode="refine", eligibility_check=True, notice_ids=selected)
    result = runner(Interpreter(DialogueInterpretation(decision="no_change",
        assistant_message="지원 자격 근거를 확인할게요.", search_plan=plan))).run(DialogueRequest(
            message="내 학년으로 지원할 수 있는지 확인해줄래?", preference_version=0,
            notice_search_enabled=True, recent_notice_ids=ids))
    assert not result.proposed_changes
    if allowed:
        assert result.search_plan == plan
        assert not result.search_plan.groups
    else:
        assert result.decision == "ask" and result.search_plan is None


def test_empty_refinement_without_eligibility_is_still_rejected():
    with pytest.raises(ValidationError):
        SearchPlan(mode="refine")
    with pytest.raises(ValidationError):
        SearchPlan(mode="search", eligibility_check=True)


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
    ("AI 인턴 공지를 찾아줘.", [], "search", [["AI", "인턴"], ["인공지능", "인턴"]], []),
    ("AI 인턴 공지를 찾아줘.", ["1", "2"], "search", [["AI", "인턴"], ["인공지능", "인턴"]], []),
    ("인공지능 관련 인턴십 공지도 보여주세요.", [], "search", [["AI", "인턴"], ["인공지능", "인턴"]], []),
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
    assert route_grounded_search(DialogueRequest(message="AI 인턴 공지를 찾아줘. 앞으로도 추천받고 싶어.",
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


@pytest.mark.parametrize("message,mode,site,eligibility",[
    ("내 관심조건 공지들보여줘","current",None,False),
    ("이전에 추천해준 공지 보여줘","history",None,False),
    ("컴퓨터융합학부에서 올린 인턴 관련 공지를 찾아줘","search","컴퓨터융합학부",False),
    ("그중 학부생이 지원할 수 있는 것만 보여줘","refine",None,True),
    ("내 학적 정보로 지원 가능한 장학금 공지를 찾아줘","search",None,True),
])
def test_grounded_user_scenario_routes(message,mode,site,eligibility):
    from app.dialogue.notice_intent import route_grounded_search
    result=route_grounded_search(DialogueRequest(message=message,preference_version=0,notice_search_enabled=True,recent_notice_ids=["1"]))
    assert result.search_plan.mode==mode
    assert result.search_plan.site_name==site
    assert result.search_plan.eligibility_check==eligibility


@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
@pytest.mark.parametrize("ids", [["1", "2"], []])
def test_eligibility_followup_question_uses_recent_sources_without_provider(runner, ids):
    class UnexpectedProvider:
        def interpret(self, request):
            pytest.fail("explicit eligibility followup must not depend on model formatting")

    response = runner(UnexpectedProvider()).run(DialogueRequest(
        message="그중 학부생이 지원할 수 있는 공지는?", preference_version=0,
        notice_search_enabled=True, recent_notice_ids=ids))
    assert not response.proposed_changes
    if ids:
        assert response.search_plan.mode == "refine"
        assert response.search_plan.eligibility_check is True
        assert not response.search_plan.notice_ids  # Backend uses only recent authorized sources.
    else:
        assert response.decision == "ask" and response.search_plan is None


def test_eligibility_followup_mixed_setting_request_still_uses_interpreter():
    from app.dialogue.notice_intent import route_grounded_search
    assert route_grounded_search(DialogueRequest(
        message="그중 학부생이 지원할 수 있는 공지는? 앞으로도 추천해줘.",
        preference_version=0, notice_search_enabled=True, recent_notice_ids=["1"])) is None


def test_profile_edit_does_not_invoke_provider_or_change_conditions():
    from app.dialogue.notice_intent import route_grounded_search
    result=route_grounded_search(DialogueRequest(message="내 학년을 2학년으로 변경해줘.",preference_version=0,notice_search_enabled=True))
    assert result.decision=="no_change" and "내 정보" in result.assistant_message
    assert not result.proposed_changes


def test_explicit_robot_topic_does_not_inherit_old_internship_purpose():
    from app.schemas.model_dialogue import ModelInterpretation
    from app.dialogue.strength_policy import resolve_model_proposal
    request=DialogueRequest(message="로봇 관련 공지를 받고싶어",preference_version=1,
        confirmed_preferences={"conditions":[{"condition_id":"c","polarity":"include","text":"AI 인턴 모집"}]})
    value=ModelInterpretation(topic="academic",decision="propose",assistant_message="제안해요.",
        proposed_changes=[{"operation":"add","condition":{"polarity":"include","strength_intent":"unspecified","text":"로봇 관련 인턴 모집"}}])
    assert resolve_model_proposal(request,value).proposed_changes[0].condition.text=="로봇 관련 공지"


def test_unusual_topic_search_returns_grounded_plan():
    from app.dialogue.notice_intent import route_grounded_search
    response=route_grounded_search(DialogueRequest(message="화성 유인 우주선 조종사 모집 공지를 찾아줘.",preference_version=0,notice_search_enabled=True))
    assert response.search_plan.groups==[["화성 유인 우주선 조종사","모집"]]
