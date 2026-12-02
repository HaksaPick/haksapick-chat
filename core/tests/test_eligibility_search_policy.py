import pytest
from app.schemas.dialogue import DialogueInterpretation, DialogueRequest, SearchPlan
from app.dialogue.workflow import BasicDialogueRunner, LangGraphDialogueRunner


class Interpreter:
    def __init__(self, result):
        self.result = result
    def interpret(self, request):
        return self.result


@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_profile_comparison_removes_literals_and_preserves_compiled_filters(runner):
    plan = SearchPlan(mode="refine", groups=[["4학년", "재학생"]],
        posted_from="2026-12-01", posted_to="2026-12-01",
        site_name="컴퓨터인공지능학부", eligibility_check=True)
    original = plan.model_dump_json()
    request = DialogueRequest(message="방금 나온 공지 중에서 내 학년으로 지원할 수 있는 것만 확인해줄래?",
        preference_version=1, notice_search_enabled=True, recent_notice_ids=["1", "2"],
        academic_profile={"year":4, "department":"컴퓨터인공지능학부", "enrollment_status":"enrolled"})
    result = runner(Interpreter(DialogueInterpretation(decision="no_change",assistant_message="확인해 볼게요.",
        search_plan=plan))).run(request)
    assert result.search_plan.groups == []
    # Date/source provenance is checked by the task compiler, not guessed from
    # phrase absence a second time in this domain-level output guard.
    assert result.search_plan.posted_from.isoformat()=="2026-12-01"
    assert result.search_plan.site_name=="컴퓨터인공지능학부"
    assert result.search_plan.eligibility_check
    assert result.search_plan.notice_ids == [] and request.recent_notice_ids == ["1", "2"]
    assert not result.proposed_changes
    assert plan.model_dump_json() == original


@pytest.mark.parametrize("runner", [BasicDialogueRunner, LangGraphDialogueRunner])
def test_explicit_region_posting_date_and_source_constraints_survive(runner):
    plan = SearchPlan(mode="refine",groups=[["대전", "4학년"], ["AI", "재학생"]],
        posted_from="2026-12-01", site_name="컴퓨터인공지능학부", eligibility_check=True)
    request = DialogueRequest(message="그중 오늘 게시된 컴퓨터인공지능학부 게시판의 대전 또는 AI 공지에서 내 학년 지원 자격을 확인해줘.",
        preference_version=0,notice_search_enabled=True,recent_notice_ids=["1"],
        academic_profile={"year":4,"department":"컴퓨터인공지능학부"})
    result = runner(Interpreter(DialogueInterpretation(decision="no_change",assistant_message="확인해 볼게요.",
        search_plan=plan))).run(request)
    assert result.search_plan.groups == [["대전"], ["AI"]]
    assert result.search_plan.posted_from.isoformat() == "2026-12-01"
    assert result.search_plan.site_name == "컴퓨터인공지능학부"


@pytest.mark.parametrize("eligibility,ids", [(False,["1"]),(True,["99"])])
def test_policy_does_not_rewrite_other_queries_or_accept_forged_ids(eligibility,ids):
    plan = SearchPlan(mode="refine",groups=[["4학년"]],notice_ids=ids,eligibility_check=eligibility)
    result = BasicDialogueRunner(Interpreter(DialogueInterpretation(decision="no_change",
        assistant_message="확인해 볼게요.",search_plan=plan))).run(DialogueRequest(message="그중 내 학년으로 확인해줘.",
        preference_version=0,notice_search_enabled=True,recent_notice_ids=["1"]))
    if eligibility:
        assert result.decision == "ask" and result.search_plan is None
    else:
        assert result.search_plan == plan
