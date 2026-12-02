from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from app.llm.adapter import dialogue_tool, LangChainClaudeInterpreter, DirectClaudeInterpreter, InvalidStructuredOutput
from app.llm.budget import PINNED_MODEL,LocalBudget
from app.schemas.dialogue import DialogueRequest


def request(message="지난 한 달 동안 올라온 AI 인턴 공지를 찾아줘.",**kw):
    return DialogueRequest(message=message,preference_version=0,notice_search_enabled=True,
        today_kst="2026-12-01",**kw)


@pytest.mark.parametrize("message",[
    "지난 한 달 동안 올라온 AI 인턴 공지를 찾아줘.",
    "저번 달에 올라온 AI 인턴 소식 좀 찾아줘.",
    "전파정보통신공학과 쪽에 올라온 AI 인턴 소식 좀 찾아줘."])
def test_requested_filters_remain_representable_without_keyword_permission(message):
    schema=dialogue_tool(request(message).model_dump_json())["input_schema"]
    defs=schema["$defs"]
    plan=next(v for v in defs.values() if "groups" in v.get("properties",{}))
    assert plan["properties"]["posted_from"]!={"type":"null"}
    assert plan["properties"]["site_name"]!={"type":"null"}


def task(**kw):
    return {"operation":"search","groups":[["AI","인턴"]],"notice_ids":[],
        "period":"rolling_months","period_count":1,"posted_from":None,"posted_to":None,
        "date_quote":"지난 한 달 동안","site_name":None,"source_quote":"",
        "eligibility_quote":"",**kw}


def compile_task(value,req=None):
    from app.dialogue.search_task import compile_search_task
    return compile_search_task(value,req or request())


@pytest.mark.parametrize("period,count,start,end",[
    ("today",0,"2026-12-01","2026-12-01"),
    ("this_week",0,"2026-11-30","2026-12-01"),
    ("last_week",0,"2026-11-23","2026-11-29"),
    ("last_month",0,"2026-11-01","2026-11-30"),
    ("rolling_months",1,"2026-11-01","2026-12-01"),
    ("rolling_days",7,"2026-11-25","2026-12-01"),
    ("rolling_weeks",2,"2026-11-18","2026-12-01"),
])
def test_calendar_period_is_calculated_by_server(period,count,start,end):
    plan=compile_task(task(period=period,period_count=count))
    assert (plan.posted_from,plan.posted_to)==(date.fromisoformat(start),date.fromisoformat(end))


@pytest.mark.parametrize("today,period,count,start,end",[
    ("2026-03-31","rolling_months",1,"2026-02-28","2026-03-31"),
    ("2024-03-31","rolling_months",1,"2024-02-29","2024-03-31"),
    ("2026-01-01","last_week",0,"2025-12-22","2025-12-28"),
    ("2026-01-01","yesterday",0,"2025-12-31","2025-12-31"),
])
def test_calendar_crosses_month_leap_year_and_year_boundaries(today,period,count,start,end):
    req=request().model_copy(update={"today_kst":date.fromisoformat(today)})
    plan=compile_task(task(period=period,period_count=count),req)
    assert (plan.posted_from.isoformat(),plan.posted_to.isoformat())==(start,end)


@pytest.mark.parametrize("period,count",[("rolling_months",0),("rolling_months",13),("rolling_days",0),("rolling_weeks",53),("today",7)])
def test_invalid_relative_period_parameters_fail_closed(period,count):
    with pytest.raises(ValueError): compile_task(task(period=period,period_count=count))


def test_unrequested_or_assistant_only_constraint_cannot_be_compiled():
    req=request("AI 인턴 공지를 찾아줘.",recent_history=[{"role":"assistant","content":"지난 한 달 동안 공지를 찾았어요."}])
    with pytest.raises(ValueError): compile_task(task(),req)
    with pytest.raises(ValueError):
        compile_task(task(period="none",period_count=0,date_quote="",site_name="전파정보통신공학과",
            source_quote="전파정보통신공학과 쪽에 올라온"),req)


def test_reference_eligibility_uses_existing_ids_and_no_publication_dates():
    req=request("아까 보여준 것들, 4학년인 내가 신청해도 되는지 봐줄래?",recent_notice_ids=["101","102"])
    plan=compile_task(task(operation="refine_eligibility",groups=[],period="none",period_count=0,
        date_quote="",eligibility_quote="4학년인 내가 신청해도 되는지"),req)
    assert plan.mode=="refine" and plan.eligibility_check and not plan.groups
    with pytest.raises(ValueError):
        compile_task(task(operation="refine_eligibility",groups=[],period="none",period_count=0,
            date_quote="",eligibility_quote="4학년인 내가 신청해도 되는지",notice_ids=["999"]),req)


def test_unused_provenance_does_not_create_filters_or_reject_valid_reference():
    req=request("아까 보여준 것들, 4학년인 내가 신청해도 되는지 봐줄래?",recent_notice_ids=["101","102"])
    plan=compile_task(task(operation="refine_eligibility",groups=[],period="none",period_count=0,
        date_quote="아까 보여준 것들",source_quote="아까 보여준 것들",site_name=None,
        eligibility_quote="4학년인 내가 신청해도 되는지"),req)
    assert plan.eligibility_check and plan.posted_from is None and plan.site_name is None
    with pytest.raises(ValueError):
        compile_task(task(period="none",period_count=0,date_quote="없는 말",posted_from="2026-12-01"),req)


def test_read_request_needs_plan_but_acknowledgement_does_not():
    from app.dialogue.search_task import parse_provider_interpretation
    raw={"topic":"academic","decision":"no_change","assistant_message":"앞서 답했어요.",
        "request_kind":"read","search_plan":None}
    with pytest.raises(ValueError,match="read_request_requires_plan"):
        parse_provider_interpretation(raw,request())
    raw["request_kind"]="conversation"
    assert parse_provider_interpretation(raw,request()).search_plan is None
    raw["request_kind"]="read"
    disabled=request().model_copy(update={"notice_search_enabled":False})
    assert parse_provider_interpretation(raw,disabled).search_plan is None
    schema=dialogue_tool(request().model_dump_json())["input_schema"]
    assert list(schema["properties"])[:2]==["request_kind","decision"]
    assert list(schema["properties"]).index("search_plan") < list(schema["properties"]).index("assistant_message")


def test_settings_only_request_cannot_also_execute_a_lookup():
    from app.dialogue.search_task import parse_provider_interpretation
    raw={"topic":"academic","decision":"propose","assistant_message":"변경안을 확인해 주세요.",
        "request_kind":"settings","search_plan":task(),"proposed_changes":[
            {"operation":"add","condition":{"polarity":"include","text":"AI 인턴 모집",
                "strength_intent":"unspecified"}}]}
    with pytest.raises(ValueError,match="future_settings_cannot_start_lookup"):
        parse_provider_interpretation(raw,request())
    raw["search_plan"]=None
    assert parse_provider_interpretation(raw,request()).decision=="propose"
    raw["request_kind"]="read"
    with pytest.raises(ValueError,match="read_request_requires_plan"):
        parse_provider_interpretation(raw,request())


@pytest.mark.parametrize("adapter_cls",[LangChainClaudeInterpreter,DirectClaudeInterpreter])
def test_both_adapters_compile_to_unchanged_domain_and_count_one_call(adapter_cls):
    adapter=adapter_cls(PINNED_MODEL,LocalBudget(2,1_000_000))
    adapter._invoke=Mock(return_value={"raw":SimpleNamespace(usage_metadata={"input_tokens":50,"output_tokens":20}),
        "parsing_error":None,"parsed":{"topic":"academic","decision":"no_change",
        "assistant_message":"공지를 확인하겠습니다.","search_plan":task()}})
    result=adapter.interpret(request())
    assert result.search_plan.posted_from==date(2026,11,1)
    assert "period" not in result.search_plan.model_dump()
    assert adapter.budget.snapshot()["attempts"]==1


def test_one_repair_receives_fixed_reason_without_raw_model_or_private_text(monkeypatch):
    recorded=[]
    monkeypatch.setattr("app.llm.adapter.record",lambda *a,**kw:recorded.append((a,kw)))
    adapter=LangChainClaudeInterpreter(PINNED_MODEL,LocalBudget(2,1_000_000))
    prompts=[]
    def invoke(self,context):
        # Copying a prior turn's quote is invalid; the correction must be based
        # only on a fixed compiler category, never that untrusted invalid value.
        prompts.append(self.system_prompt)
        payload=task(date_quote="private-not-in-current-message") if len(prompts)==1 else task()
        return {"raw":SimpleNamespace(usage_metadata={"input_tokens":50,"output_tokens":20}),
            "parsing_error":None,"parsed":{"topic":"academic","decision":"no_change",
            "assistant_message":"확인하겠습니다.","search_plan":payload}}
    monkeypatch.setattr(LangChainClaudeInterpreter,"_invoke",invoke)
    assert adapter.interpret(request()).search_plan.posted_from==date(2026,11,1)
    assert adapter.budget.snapshot()["attempts"]==2
    assert any(kw.get("reason")=="unsupported_publication_constraint" for _,kw in recorded)
    assert "private-not-in-current-message" not in str(recorded)
    from app.llm.adapter import TASK_REPAIR
    assert TASK_REPAIR["unsupported_publication_constraint"] in prompts[1]
    assert "private-not-in-current-message" not in prompts[1]
