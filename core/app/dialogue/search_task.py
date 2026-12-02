"""Compile a semantic model task into the unchanged, validated read-only contract."""
from calendar import monthrange
from datetime import date,timedelta

from app.schemas.dialogue import DialogueRequest,SearchPlan
from app.schemas.model_dialogue import ProviderSearchTask,ProviderDialogueInterpretation,ModelInterpretation


def _supported(quote,request):
    return bool(quote.strip() and quote in request.message)


def _month_shift(day,count):
    serial=day.year*12+day.month-1+count
    year,month=divmod(serial,12)
    return date(year,month+1,min(day.day,monthrange(year,month+1)[1]))


def _period(task,request):
    if task.period=="none":
        if task.posted_from or task.posted_to or task.period_count:
            raise ValueError("inconsistent_publication_period")
        return None,None
    if not _supported(task.date_quote,request):
        raise ValueError("unsupported_publication_constraint")
    if task.period=="explicit":
        if task.period_count or not (task.posted_from or task.posted_to):
            raise ValueError("invalid_explicit_period")
        return (date.fromisoformat(task.posted_from) if task.posted_from else None,
                date.fromisoformat(task.posted_to) if task.posted_to else None)
    if task.posted_from or task.posted_to or request.today_kst is None:
        raise ValueError("invalid_relative_period")
    day=request.today_kst
    if task.period in {"rolling_days","rolling_weeks","rolling_months"}:
        if (task.period_count<1 or (task.period=="rolling_months" and task.period_count>12)
                or (task.period=="rolling_weeks" and task.period_count>52)):
            raise ValueError("invalid_period_count")
        count=task.period_count*(7 if task.period=="rolling_weeks" else 1)
        start=(_month_shift(day,-task.period_count) if task.period=="rolling_months"
               else day-timedelta(days=count-1))
        return start,day
    if task.period_count:
        raise ValueError("unexpected_period_count")
    if task.period=="today": return day,day
    if task.period=="yesterday": return day-timedelta(days=1),day-timedelta(days=1)
    if task.period=="this_week": return day-timedelta(days=day.weekday()),day
    if task.period=="last_week":
        monday=day-timedelta(days=day.weekday())
        return monday-timedelta(days=7),monday-timedelta(days=1)
    if task.period=="this_month": return day.replace(day=1),day
    if task.period=="last_month":
        end=day.replace(day=1)-timedelta(days=1)
        return end.replace(day=1),end
    if task.period=="this_year": return day.replace(month=1,day=1),day
    if task.period=="last_year": return date(day.year-1,1,1),date(day.year-1,12,31)
    raise ValueError("invalid_publication_period")


def compile_search_task(value,request:DialogueRequest):
    task=ProviderSearchTask.model_validate(value)
    if not request.notice_search_enabled:
        raise ValueError("search_disabled")
    mode=task.operation.removesuffix("_eligibility")
    eligibility=task.operation.endswith("_eligibility")
    if eligibility and not _supported(task.eligibility_quote,request):
        raise ValueError("unsupported_eligibility_constraint")
    if task.site_name is not None and not _supported(task.source_quote,request):
        raise ValueError("unsupported_publishing_source")
    # Provenance for an inactive field is inert metadata, not a filter. Only
    # effective constraints require a supported quote; never fail or create a
    # constraint merely because the model annotated an unused slot.
    start,end=_period(task,request)
    if mode in {"refine","details","reason"} and (not request.recent_notice_ids
            or not set(task.notice_ids)<=set(request.recent_notice_ids)):
        raise ValueError("invalid_search_reference")
    if mode in {"current","history","details","reason"} and (
            start or end or task.site_name or eligibility):
        raise ValueError("invalid_reference_filters")
    return SearchPlan(mode=mode,groups=task.groups,notice_ids=task.notice_ids,
        posted_from=start,posted_to=end,site_name=task.site_name,eligibility_check=eligibility)


def parse_provider_interpretation(value,request):
    # Existing domain adapters/fakes keep their contract. Real provider tools send
    # the task schema; all compiled outputs still pass original domain validation.
    if isinstance(value,dict) and ("request_kind" in value or (
            isinstance(value.get("search_plan"),dict) and "operation" in value["search_plan"])):
        parsed=ProviderDialogueInterpretation.model_validate(value)
        if parsed.request_kind=="settings" and parsed.search_plan is not None:
            raise ValueError("future_settings_cannot_start_lookup")
        if (request.notice_search_enabled and parsed.request_kind=="read" and parsed.decision!="ask"
                and parsed.search_plan is None):
            raise ValueError("read_request_requires_plan")
        plan=compile_search_task(parsed.search_plan,request) if parsed.search_plan else None
        value={**parsed.model_dump(exclude={"request_kind"}),"search_plan":plan.model_dump() if plan else None}
    return ModelInterpretation.model_validate(value)
