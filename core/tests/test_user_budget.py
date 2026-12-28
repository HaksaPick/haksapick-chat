from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import sqlite3
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from app.llm.budget import DailyBudget, BudgetExceeded, RESERVE_MICRO_USD
from app.llm.fair_budget import FairLedger
from app.main import create_app


def test_user_exhaustion_does_not_consume_global_or_block_other_user(tmp_path):
    g = FairLedger(10, 10_000_000, str(tmp_path/'budget'), 'day')
    a, b = g.for_user('A', 1, 1_000_000), g.for_user('B', 1, 1_000_000)
    a.reserve()
    before = g.snapshot()
    with pytest.raises(BudgetExceeded, match='user_daily_call_limit'):
        a.reserve()
    assert g.snapshot() == before
    b.reserve()
    assert g.snapshot()['attempts'] == 2


def test_global_cap_still_blocks_new_user(tmp_path):
    g = FairLedger(1, 10_000_000, str(tmp_path/'budget'), 'day')
    g.for_user('A', 5, 1_000_000).reserve()
    with pytest.raises(BudgetExceeded, match='^daily_call_limit$'):
        g.for_user('B', 5, 1_000_000).reserve()
    assert g._row(g.for_user('B', 5, 1_000_000).subject) == (0, 0, 0)


def test_cost_settlement_and_missing_usage_both_levels(tmp_path):
    g = FairLedger(10, 10_000_000, str(tmp_path/'budget'), 'day')
    u = g.for_user('private-owner', 10, RESERVE_MICRO_USD)
    u.reserve()
    u.settle(None, None)
    with pytest.raises(BudgetExceeded, match='user_daily_cost_limit'):
        u.reserve()
    u.settle(100, 20)
    assert g._row(u.subject) == (1, 300, 300)
    assert g.snapshot()['reserved_micro_usd'] == 300
    assert b'private-owner' not in (tmp_path/'budget').read_bytes()
    assert 'subject' not in str(u.snapshot())


def test_parallel_instances_enforce_user_and_global(tmp_path):
    path = str(tmp_path/'budget')
    FairLedger(8, 10_000_000, path, 'day')
    def attempt(i):
        g = FairLedger(8, 10_000_000, path, 'day')
        try:
            g.for_user('A' if i % 2 else 'B', 3, 10_000_000).reserve()
            return True
        except BudgetExceeded:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(24))) == 6
    g = FairLedger(8, 10_000_000, path, 'day')
    g.for_user('C', 3, 10_000_000).reserve()
    g.for_user('D', 3, 10_000_000).reserve()
    assert g.snapshot()['attempts'] == 8


def test_write_failure_rolls_back_both_accounts(tmp_path):
    path = str(tmp_path/'budget')
    g = FairLedger(10, 10_000_000, path, 'day')
    u = g.for_user('A', 3, 1_000_000)
    with g.db:
        g.db.execute("CREATE TRIGGER fail_global BEFORE UPDATE ON daily_ai_budget BEGIN SELECT RAISE(ABORT,'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        u.reserve()
    assert g.snapshot()['attempts'] == 0
    assert g._row(u.subject) == (0, 0, 0)


def test_restart_midnight_and_previous_day_settlement(monkeypatch, tmp_path):
    monkeypatch.setenv('HAKSAPICK_BUDGET_LEDGER_PATH', str(tmp_path/'budget'))
    monkeypatch.setenv('HAKSAPICK_DAILY_MAX_CALLS', '10')
    monkeypatch.setenv('HAKSAPICK_DAILY_BUDGET_USD', '10')
    monkeypatch.setenv('HAKSAPICK_USER_DAILY_MAX_CALLS', '1')
    now = [datetime(2026, 12, 3, 14, 59, tzinfo=timezone.utc)]
    daily = DailyBudget(lambda: now[0])
    old = daily.for_user('A')
    old.reserve()
    with pytest.raises(BudgetExceeded, match='user_daily_call_limit'):
        DailyBudget(lambda: now[0]).for_user('A').reserve()
    now[0] += timedelta(minutes=2)
    fresh = daily.for_user('A')
    fresh.reserve()
    old.settle(1, 1)
    assert old.parent.snapshot()['settled_micro_usd'] == 7
    assert fresh.parent.snapshot()['settled_micro_usd'] == 0


def test_migrate_legacy_without_erasing_usage(tmp_path):
    path = str(tmp_path/'budget')
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE daily_ai_budget(day TEXT PRIMARY KEY, attempts INTEGER NOT NULL, reserved INTEGER NOT NULL)')
        db.execute("INSERT INTO daily_ai_budget VALUES ('day',7,700)")
    g = FairLedger(10, 10_000_000, path, 'day')
    assert g.snapshot()['attempts'] == 7
    assert g.snapshot()['reserved_micro_usd'] == 700
    g.for_user('A', 3, 1_000_000).reserve()
    assert g.snapshot()['attempts'] == 8


def test_settlement_failure_rolls_back_global_and_user(tmp_path):
    g = FairLedger(10, 10_000_000, str(tmp_path/'budget'), 'day')
    u = g.for_user('A', 3, 1_000_000)
    u.reserve()
    before = g.snapshot()
    with g.db:
        g.db.execute("CREATE TRIGGER fail_user BEFORE UPDATE ON user_ai_budget BEGIN SELECT RAISE(ABORT,'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        u.settle(1, 1)
    assert g.snapshot() == before
    assert g._row(u.subject) == (1, RESERVE_MICRO_USD, 0)


def test_common_analysis_global_only_personal_both(tmp_path):
    from app.notice.pipeline import build_claude_pipeline
    g = FairLedger(10, 10_000_000, str(tmp_path/'budget'), 'day')
    u = g.for_user('A', 1, 1_000_000)
    pipeline = build_claude_pipeline(budget=g, personal_budget=u, engine='basic')
    assert pipeline._notice_interpreter.budget is g
    assert pipeline._recommendation_interpreter.budget is u
    g.reserve()  # Common analysis does not charge A.
    assert g._row(u.subject)[0] == 0
    u.reserve()
    with pytest.raises(BudgetExceeded, match='user_daily_call_limit'):
        g.check_user(u)


@pytest.mark.parametrize('engine', ['basic', 'langgraph'])
@pytest.mark.parametrize('global_calls,user_calls,kept', [(20, 1, 1), (3, 5, 1)])
def test_limit_during_batch_keeps_paid_work(tmp_path, engine, global_calls, user_calls, kept):
    from app.notice.pipeline import RecommendationPipeline
    from test_recommendation_pipeline import Common, Personal, notice, run
    g = FairLedger(global_calls, 10_000_000, str(tmp_path/'budget'), 'day')
    u = g.for_user('A', user_calls, 5_000_000)

    class PaidCommon(Common):
        budget = g
        def interpret(self, value):
            self.budget.reserve(max_output_tokens=3072)
            self.budget.settle(1000, 100, max_output_tokens=3072)
            return super().interpret(value)

    class PaidPersonal(Personal):
        budget = u
        def interpret(self, request):
            self.budget.reserve(max_output_tokens=8192)
            self.budget.settle(1000, 100, max_output_tokens=8192)
            return super().interpret(request)

    pipeline = RecommendationPipeline(PaidCommon(), PaidPersonal(), analysis_revision='fake',
                                      engine=engine, budget=g, cache_capacity=0)
    batch = run(pipeline, [notice('a'), notice('b')])
    assert len(batch.results) == kept
    assert [(f.stage, f.reason) for f in batch.failures] == [('recommendation', 'budget_blocked')]
    assert len(batch.common_analyses) == 2  # Paid shared analyses still reach the Backend cache.
    assert batch.recommendation_attempts == kept


def test_http_user_reason_missing_identity_and_auth(monkeypatch, tmp_path):
    monkeypatch.setenv('HAKSAPICK_CORE_INTERNAL_TOKEN', 'test-only-token')
    monkeypatch.setenv('HAKSAPICK_PAID_ENABLED', '1')
    monkeypatch.setenv('HAKSAPICK_BUDGET_LEDGER_PATH', str(tmp_path/'budget'))
    monkeypatch.setenv('HAKSAPICK_DAILY_MAX_CALLS', '10')
    monkeypatch.setenv('HAKSAPICK_DAILY_BUDGET_USD', '10')
    monkeypatch.setenv('HAKSAPICK_USER_DAILY_MAX_CALLS', '1')
    class Fake:
        def __init__(self, model, budget): self.budget = budget
        def interpret(self, request):
            self.budget.reserve()
            raise RuntimeError('synthetic_missing_usage')
    body = {'message':'학교 소식 좀 도와줘', 'preference_version':0}
    headers = {'X-HaksaPick-Internal-Token':'test-only-token', 'X-HaksaPick-Budget-Owner':'A'}
    with patch('app.main.LangChainClaudeInterpreter', Fake), TestClient(create_app()) as c:
        assert c.post('/internal/haksapick/interpret', json=body, headers={'X-HaksaPick-Budget-Owner':'A'}).status_code == 401
        assert c.post('/internal/haksapick/interpret', json=body, headers={'X-HaksaPick-Internal-Token':'test-only-token'}).status_code == 422
        assert c.post('/internal/haksapick/interpret', json=body, headers=headers).status_code == 503
        response = c.post('/internal/haksapick/interpret', json=body, headers=headers)
        assert response.status_code == 429 and response.json()['detail'] == 'user_daily_call_limit'
        headers['X-HaksaPick-Budget-Owner'] = 'B'
        assert c.post('/internal/haksapick/interpret', json=body, headers=headers).status_code == 503


def test_recommendation_user_limit_blocks_before_common_work(monkeypatch, tmp_path):
    from test_recommendation_api import payload
    from test_recommendation_pipeline import Common, Personal, NOW
    from app.notice.pipeline import RecommendationPipeline
    monkeypatch.setenv('HAKSAPICK_CORE_INTERNAL_TOKEN', 'test-only-token')
    monkeypatch.setenv('HAKSAPICK_PAID_ENABLED', '1')
    monkeypatch.setenv('HAKSAPICK_RECOMMENDATION_ENABLED', '1')
    monkeypatch.setenv('HAKSAPICK_BUDGET_LEDGER_PATH', str(tmp_path/'ledger'))
    monkeypatch.setenv('HAKSAPICK_DAILY_MAX_CALLS', '10')
    monkeypatch.setenv('HAKSAPICK_DAILY_BUDGET_USD', '10')
    monkeypatch.setenv('HAKSAPICK_USER_DAILY_MAX_CALLS', '1')
    builds = []
    def fake_build(*, budget, personal_budget, cache_capacity):
        builds.append(True)
        personal_budget.reserve()
        return RecommendationPipeline(Common(), Personal(), analysis_revision='fake', engine='basic')
    headers = {'X-HaksaPick-Internal-Token':'test-only-token', 'X-HaksaPick-Budget-Owner':'A'}
    with patch('app.main.build_claude_pipeline', fake_build), TestClient(create_app(clock=lambda: NOW)) as c:
        assert c.post('/internal/haksapick/recommend', json=payload(), headers=headers).status_code == 200
        response = c.post('/internal/haksapick/recommend', json=payload(), headers=headers)
        assert response.status_code == 429
        assert response.json()['detail'] == 'user_daily_call_limit'
        assert len(builds) == 1
        headers['X-HaksaPick-Budget-Owner'] = 'B'
        assert c.post('/internal/haksapick/recommend', json=payload(), headers=headers).status_code == 200
        assert len(builds) == 2
