"""New frozen paraphrases and mixed settings requests; synthetic, no DB/UI."""
import hashlib,json,os,sys,time
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from search_semantics import grade,PROFILE,SEARCH_HISTORY,POLLUTED,ROOT
from app.schemas.dialogue import DialogueRequest
from app.llm.adapter import LangChainClaudeInterpreter
from app.llm.budget import DailyBudget,PINNED_MODEL
from app.guardrails.output import inspect_output


def fixtures():
    specs=[
        ("new_reference_words","위에 찾은 두 공지의 지원 요건을 내 정보와 비교해줘.","refine",True,None,None,"no_change",SEARCH_HISTORY,["101","102"]),
        ("new_profile_question","내가 지원할 만한지 앞의 결과만 봐줘.","refine",True,None,None,"no_change",SEARCH_HISTORY,["101","102"]),
        ("new_topic_after_profile","장학금 소식 새로 찾아줘.","search",False,None,None,"no_change",POLLUTED,["101","102"]),
        ("new_source_words","게시처가 전파정보통신공학과인 AI 인턴 소식을 찾아줘.","search",False,None,"전파정보통신공학과","no_change",[],[]),
        ("new_month_words","이번 달에 게시한 AI 인턴 모집을 보여줘.","search",False,["2026-12-01","2026-12-01"],None,"no_change",[],[]),
        ("new_two_weeks","최근 2주 사이에 올라온 AI 인턴 공지 찾아줘.","search",False,["2026-11-18","2026-12-01"],None,"no_change",[],[]),
        ("future_after_results","앞으로도 AI 인턴 소식을 받아보고 싶어.",None,False,None,None,"propose",SEARCH_HISTORY,["101","102"]),
        ("mixed_current_future","AI 인턴 공지를 지금 찾아주고, 다음 모집도 알려줘.","search",False,None,None,"propose",[],[]),
    ]
    rows=[]
    for key,text,mode,eligibility,dates,board,decision,history,ids in specs:
        rows.append({"key":key,"request":DialogueRequest(message=text,preference_version=0,
            today_kst="2026-12-01",notice_search_enabled=True,academic_profile=PROFILE,
            recent_history=history,recent_notice_ids=ids),
            "expected":{"mode":mode,"eligibility":eligibility,"dates":dates,"board":board,
                "decision":decision,"topic":"intern" if mode=="search" and "AI" in text else None}})
    return rows


def main():
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument("--paid",action="store_true")
    parser.add_argument("--chain-only",action="store_true")
    parser.add_argument("--cases",nargs="+")
    parser.add_argument("--output",default="search-task-new-holdout.json");args=parser.parse_args()
    items=fixtures();frozen=[{**i,"request":i["request"].model_dump(mode="json")} for i in items]
    if args.chain_only:
        # Regression added AFTER the actual repeated-followup UI failure. It is
        # not a fresh holdout. Public notice facts + synthetic history only.
        source="[공지 ID 2027] AI 해외 인턴 모집. 지원 자격: 관련 STEM 학부 3~4학년 재학생, 5학기 이상 수료, 영어 의사소통. 모집: 2026년 11월 16일~19일. 지원 가능 여부: 확인 필요.\n[공지 ID 1829] AI 인턴십 안내. 본문과 자격은 원문에서 별도 확인 필요."
        history=[{"role":"user","content":"AI나 인공지능 분야 인턴십 올라온 거 있어?"},
            {"role":"assistant","content":"수집한 공지 2건을 찾았어요.\n"+source},
            {"role":"user","content":"방금 나온 공지 중에서 내 학년으로 지원할 수 있는 것만 확인해줄래?"},
            {"role":"assistant","content":"지원 자격을 확인할 후보 공지를 찾았어요. 최종 자격 판단이 아니며 내 정보 4학년과 추가 조건을 확인해야 해요.\n"+source}]
        items=[{"key":"repeated_profile_after_eligibility","request":DialogueRequest(
            message="아까 보여준 것들, 4학년인 내가 신청해도 되는지 봐줄래?",preference_version=0,
            today_kst="2026-12-02",notice_search_enabled=True,academic_profile=PROFILE,
            recent_history=history,recent_notice_ids=["2027","1829"]),
            "expected":{"mode":"refine","eligibility":True,"dates":None,"board":None,"decision":"no_change","topic":None}}]
        frozen=[{**i,"request":i["request"].model_dump(mode="json")} for i in items]
    if args.cases:
        if not set(args.cases)<={i["key"] for i in items}:raise ValueError("unknown_case_key")
        items=[i for i in items if i["key"] in args.cases]
        frozen=[{**i,"request":i["request"].model_dump(mode="json")} for i in items]
    repeats=[1,2,3] if args.chain_only else [1,2]
    report={"model":PINNED_MODEL,"scope":f"{len(items)} synthetic tasks, {len(repeats)} trials each; planner only, no DB/UI",
        "fixture_sha256":hashlib.sha256(json.dumps(frozen,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
        "fixtures":frozen,"trials":[]}
    if Path(args.output).name!=args.output: raise ValueError("output_must_be_basename")
    out=ROOT/".runtime"/args.output
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if not args.paid: print(f"Frozen {len(items)} tasks before inference");return
    from run_host import read_config,config_value
    config=read_config(ROOT/".env.host")
    for key in ["ANTHROPIC_API_KEY","HAKSAPICK_DAILY_MAX_CALLS","HAKSAPICK_DAILY_BUDGET_USD"]:
        os.environ[key]=config_value(config,key)
    os.environ["HAKSAPICK_BUDGET_LEDGER_PATH"]=str((ROOT/".runtime/ai-budget.sqlite3").resolve())
    daily=DailyBudget(lambda:datetime.now(timezone.utc));report["budget_before"]=daily.current().snapshot()
    for repetition in repeats:
        for item in items:
            started=time.monotonic();row={"case":item["key"],"repetition":repetition}
            try:
                value=LangChainClaudeInterpreter(PINNED_MODEL,daily.current()).interpret(item["request"])
                value,reason=inspect_output(value,item["request"])
                row.update(issues=grade(value,item),decision=value.decision,
                    plan=value.search_plan.model_dump(mode="json") if value.search_plan else None,
                    guard_reason=reason)
            except Exception as exc:
                row.update(issues=["contract_or_provider_error"],error_type=type(exc).__name__)
            row["passed"]=not row["issues"];row["duration_ms"]=round((time.monotonic()-started)*1000)
            report["trials"].append(row);report["budget_after"]=daily.current().snapshot()
            out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            print(json.dumps({k:v for k,v in row.items() if k!="plan"},ensure_ascii=True),flush=True)
    report["passed"]=sum(t["passed"] for t in report["trials"])
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"passed":report["passed"],"total":len(report["trials"])}))


if __name__=="__main__": main()
