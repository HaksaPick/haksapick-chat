from datetime import datetime

import pytest

from app.notice.pipeline import RecommendationPipeline
from app.notice.recommendation_baseline import LexicalRecommendationInterpreter
from evaluation.pipeline_run import ObservedCommon, evaluate
from evaluation.recommendation_run import load_cases, summarize


class Common:
    def __init__(self, fixtures):
        self.fixtures = fixtures
        self.calls = []

    def interpret(self, notice):
        self.calls.append(notice.notice_id)
        return self.fixtures[notice.notice_id]


@pytest.mark.parametrize("engine", ["basic", "langgraph"])
def test_e2e_runner_cold_and_warm_mock(engine):
    cases = [c for c in load_cases()[1] if c["split"] == "holdout"]
    delegate = Common({c["case_id"]: c["common_analysis"] for c in cases})
    common = ObservedCommon(delegate)
    pipeline = RecommendationPipeline(common, LexicalRecommendationInterpreter(),
                                      analysis_revision="mock-v1", engine=engine)
    rows, warm = evaluate(cases, pipeline, common)
    assert len(rows) == 6 and summarize(rows)["errors"] == 0
    assert len(delegate.calls) == 6
    assert all(r["common_analysis"] is not None and r["analysis_attempts"] == 1 for r in rows)
    assert warm["cache_reuse_verified"]
    assert warm["result"]["preference_version"] == 2
    assert warm["common_analysis"] is None


def test_e2e_runner_analysis_failure_is_counted():
    cases = [c for c in load_cases()[1] if c["split"] == "holdout"]
    delegate = Common({c["case_id"]: c["common_analysis"] for c in cases[1:]})
    common = ObservedCommon(delegate)
    pipeline = RecommendationPipeline(common, LexicalRecommendationInterpreter(),
                                      analysis_revision="mock-v1", engine="basic")
    rows, warm = evaluate(cases, pipeline, common)
    assert summarize(rows)["errors"] == 1
    assert rows[0]["failure_stage"] == "analysis"
    assert rows[0]["common_analysis"] is None
    assert warm["cache_reuse_verified"]
    assert len(delegate.calls) == 6
