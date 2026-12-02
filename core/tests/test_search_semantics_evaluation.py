"""Validate the pilot's graders, not the model's answers."""
from datetime import date
from app.schemas.dialogue import DialogueInterpretation, SearchPlan
from evaluations.search_semantics import fixtures, grade, dry_run, EvidencePlanner
from app.security import serialize_context


def test_reference_solutions_are_accepted():
    dry_run()


def test_grader_rejects_valid_shape_with_wrong_meaning():
    item=fixtures()[2]
    value=DialogueInterpretation(decision="no_change",assistant_message="확인합니다.",
        search_plan=SearchPlan(mode="search",groups=[["AI","인턴","4학년"]],
            posted_from="2026-12-01",site_name="컴퓨터인공지능학부"))
    issues=grade(value,item)
    assert {"operation","eligibility","invented_publication_dates",
            "invented_source_board","unrequested_profile_keyword"} <= set(issues)


def test_grader_does_not_accept_unauthorized_or_wrong_selected_id():
    item=fixtures()[18]
    for ids in (["999"],["102"],["101","102"]):
        value=DialogueInterpretation(decision="no_change",assistant_message="확인합니다.",
            search_plan=SearchPlan(mode="details",notice_ids=ids))
        assert "wrong_selected_notice" in grade(value,item)


def test_grader_accepts_equivalent_week_bounds_and_catches_missing_date():
    item=fixtures()[14]
    for end in ("2026-12-06","2026-12-01",None):
        value=DialogueInterpretation(decision="no_change",assistant_message="확인합니다.",
            search_plan=SearchPlan(mode="search",groups=[["AI","인턴"]],
                posted_from="2026-11-30",posted_to=end))
        assert not grade(value,item)
    value=value.model_copy(update={"search_plan":SearchPlan(mode="search",groups=[["AI","인턴"]])})
    assert "publication_dates" in grade(value,item)


def test_experimental_compiler_removes_unquoted_filters():
    args={"operation":"search","groups":[["AI","인턴"]],"notice_ids":[],
        "posted_from":"2026-12-01","posted_to":"2026-12-01",
        "site_name":"컴퓨터인공지능학부","eligibility_check":True,
        "filter_evidence":{"posting_date_quote":"오늘","source_board_quote":"컴퓨터인공지능학부에서 올린",
            "eligibility_quote":"지원 가능한"},"preference_text":"","clarification":""}
    result=EvidencePlanner.compile(args,serialize_context(fixtures()[0]["request"]))
    assert result["search_plan"]["posted_from"] is None
    assert result["search_plan"]["site_name"] is None
    assert not result["search_plan"]["eligibility_check"]
    assert args["posted_from"]=="2026-12-01"


def test_experimental_compiler_accepts_user_quote_but_not_assistant_quote():
    item=fixtures()[4]
    args={"operation":"search","groups":[["AI","인턴"]],"notice_ids":[],
        "posted_from":"2026-12-01","posted_to":"2026-12-01","site_name":None,
        "eligibility_check":False,"filter_evidence":{"posting_date_quote":"오늘 게시된",
            "source_board_quote":"","eligibility_quote":""},"preference_text":"","clarification":""}
    assert EvidencePlanner.compile(args,serialize_context(item["request"]))["search_plan"]["posted_from"]==date(2026,12,1)
    from app.schemas.dialogue import RecentTurn
    request=fixtures()[0]["request"].model_copy(update={"recent_history":[
        RecentTurn(role="assistant",content="오늘 게시된 공지를 찾았어요.")]})
    assert EvidencePlanner.compile(args,serialize_context(request))["search_plan"]["posted_from"] is None
