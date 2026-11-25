from datetime import datetime, timezone
from dataclasses import asdict
import pytest

from app.llm.budget import LocalBudget
from app.notice.pipeline import RecommendationPipeline, build_claude_pipeline
from app.schemas.notice import NoticeInput
from app.schemas.recommendation import AcademicProfile, RecommendationJudgment
from test_recommendation_policy import inputs, judgment, MockInterpreter, NOW


class Common:
    def __init__(self, fail=()):
        self.calls = []
        self.fail = set(fail)

    def interpret(self, notice):
        self.calls.append(notice.notice_id)
        if notice.notice_id in self.fail:
            raise RuntimeError("PRIVATE_PROVIDER_ERROR")
        return MockInterpreter().interpret(notice)


class Personal:
    def __init__(self, fail=()):
        self.calls = []
        self.fail = set(fail)

    def interpret(self, req):
        self.calls.append((req.notice.notice_id, req.preference_version))
        if req.notice.notice_id in self.fail:
            raise RuntimeError("PRIVATE_PROVIDER_ERROR")
        status = "unknown" if req.academic_profile.year is None else (
            "met_stated_requirements" if req.academic_profile.year >= 3 else "unmet")
        return judgment(notice_id=req.notice.notice_id, eligibility=status,
                        eligibility_reason="학년 정보 비교")


@pytest.fixture(params=["basic", "langgraph"])
def setup(request):
    common, personal = Common(), Personal()
    return RecommendationPipeline(common, personal, analysis_revision="mock-v1",
                                  engine=request.param), common, personal


def run(pipeline, notices, **changes):
    req = inputs()
    args = dict(confirmed_preferences=req.confirmed_preferences, preference_version=3,
                academic_profile=req.academic_profile, now=NOW)
    return pipeline.run(notices, **(args | changes))


def notice(cid="n"):
    return inputs().notice.model_copy(update={"notice_id": cid})


def test_reuse_common_not_user_judgment(setup):
    pipeline, common, personal = setup
    n = notice()
    first = run(pipeline, [n, n])
    second = run(pipeline, [n], preference_version=4, academic_profile=AcademicProfile(
        year=1, enrollment_status="enrolled"))
    assert first.total == 1 and first.input_count == 2 and first.duplicate_count == 1
    assert first.results[0].primary_bucket == "recommend"
    assert second.results[0].primary_bucket == "ineligible"
    assert second.results[0].preference_version == 4
    assert common.calls == ["n"]
    assert personal.calls == [("n", 3), ("n", 4)]
    assert (second.cache_hits, second.analysis_attempts, second.recommendation_attempts) == (1, 0, 1)


def test_changed_notice_and_publication_invalidate(setup):
    pipeline, common, _ = setup
    n = notice()
    versions = [n, n.model_copy(update={"version": "2"}),
                n.model_copy(update={"content": n.content + "\n추가 안내"}),
                n.model_copy(update={"published_at": datetime(2026, 11, 20, tzinfo=timezone.utc)}),
                n.model_copy(update={"source_url": "https://example.edu/updated"})]
    for item in versions:
        assert run(pipeline, [item]).analysis_attempts == 1
    assert len(common.calls) == 5


def test_failure_isolation_no_silent_drop(setup):
    pipeline, common, personal = setup
    common.fail.add("a")
    personal.fail.add("b")
    result = run(pipeline, [notice("a"), notice("b"), notice("c")])
    assert result.total == 3
    assert [r.notice_id for r in result.results] == ["c"]
    assert [(f.notice_id, f.stage, f.primary_bucket) for f in result.failures] == [
        ("a", "analysis", "analysis_error"), ("b", "recommendation", "analysis_error")]
    assert result.analysis_attempts == 3 and result.recommendation_attempts == 2
    assert "PRIVATE_PROVIDER_ERROR" not in str(asdict(result))
    common.fail.clear()
    personal.fail.clear()
    retry = run(pipeline, [notice("a"), notice("b")])
    assert retry.total == 2 and not retry.failures
    assert retry.cache_hits == 1 and retry.analysis_attempts == 1


def test_no_lexical_hit_does_not_drop_notice(setup):
    pipeline, _, personal = setup
    n = notice()
    # No literal hit in notice title/body, but semantic interpreter still runs.
    prefs = inputs().confirmed_preferences.model_copy(deep=True)
    prefs.conditions[0].text = "인턴십"
    result = run(pipeline, [n], confirmed_preferences=prefs)
    assert result.total == 1 and personal.calls == [("n", 3)]


def test_reject_batch_before_interpreter_call(setup):
    pipeline, common, personal = setup
    n = notice()
    with pytest.raises(ValueError, match="conflicting_notice_versions"):
        run(pipeline, [n, n.model_copy(update={"version": "2"})])
    with pytest.raises(ValueError, match="invalid_preference_version"):
        run(pipeline, [n], preference_version=True)
    with pytest.raises(ValueError, match="timezone_required"):
        run(pipeline, [n], now=datetime(2026, 11, 26))
    with pytest.raises(ValueError, match="candidate_batch_limit"):
        run(pipeline, [n] * 101)
    prefs = inputs().confirmed_preferences.model_copy(deep=True)
    prefs.conditions.append(prefs.conditions[0])
    with pytest.raises(ValueError, match="duplicate_condition_id"):
        run(pipeline, [n], confirmed_preferences=prefs)
    assert common.calls == personal.calls == []


def test_invalid_personal_output_isolated(setup):
    pipeline, _, personal = setup
    personal.interpret = lambda req: judgment(notice_id="wrong")
    result = run(pipeline, [notice()])
    assert not result.results and result.failures[0].reason == "recommendation_failed"


def test_cache_capacity_and_clear():
    common, personal = Common(), Personal()
    p = RecommendationPipeline(common, personal, analysis_revision="mock-v1",
                               engine="basic", cache_capacity=1)
    for cid in ("a", "b", "a"):
        assert run(p, [notice(cid)]).analysis_attempts == 1
    p.clear_cache()
    assert run(p, [notice("a")]).analysis_attempts == 1


@pytest.mark.parametrize("engine", ["basic", "langgraph"])
def test_shared_budget_blocks_recommendation_and_later_analysis(engine):
    budget = LocalBudget(1, 1_000_000)
    class PaidCommon(Common):
        def interpret(self, n):
            budget.reserve()
            result = super().interpret(n)
            budget.settle(100, 100)
            return result
    common, personal = PaidCommon(), Personal()
    common.budget = personal.budget = budget
    p = RecommendationPipeline(common, personal, analysis_revision="mock-v1",
                               engine=engine, budget=budget)
    result = run(p, [notice("a"), notice("b")])
    assert result.total == 2 and not result.results
    assert [(f.stage, f.reason) for f in result.failures] == [
        ("recommendation", "budget_blocked"), ("analysis", "budget_blocked")]
    assert result.budget_after["attempts"] == 1
    assert personal.calls == []
    assert result.analysis_attempts == 1 and result.recommendation_attempts == 0


def test_split_budget_rejected():
    common, personal = Common(), Personal()
    common.budget = LocalBudget(2, 1_000_000)
    personal.budget = LocalBudget(2, 1_000_000)
    with pytest.raises(ValueError, match="shared_pipeline_budget_required"):
        RecommendationPipeline(common, personal, analysis_revision="mock-v1",
                               engine="basic", budget=common.budget)


@pytest.mark.parametrize("adapter", ["langchain", "sdk"])
@pytest.mark.parametrize("engine", ["basic", "langgraph"])
def test_factory_no_paid_call(adapter, engine):
    budget = LocalBudget(2, 1_000_000)
    p = build_claude_pipeline(budget=budget, adapter=adapter, engine=engine)
    result = run(p, [])
    assert result.total == 0 and budget.snapshot()["attempts"] == 0
