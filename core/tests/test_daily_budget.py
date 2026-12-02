from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from app.llm.budget import DailyBudget
from app.main import create_app


def test_approved_cap_expansion_preserves_ledger_and_remains_bounded(tmp_path):
    import sqlite3
    import pytest
    from app.llm.budget import PersistentDailyLedger, BudgetExceeded
    path = str(tmp_path / "ledger.sqlite3")
    day = "2026-12-01"
    old = PersistentDailyLedger(200, 5_000_000, path, day)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE daily_ai_budget SET attempts=200,reserved=1400,settled=1400 WHERE day=?", (day,))
    with pytest.raises(BudgetExceeded, match="daily_call_limit"):
        old.reserve()
    expanded = PersistentDailyLedger(300, 5_000_000, path, day)
    assert expanded.snapshot()["attempts"] == 200
    assert expanded.snapshot()["settled_micro_usd"] == 1400
    expanded.reserve()
    expanded.settle(1, 1)
    assert expanded.snapshot()["attempts"] == 201
    with sqlite3.connect(path) as db:
        db.execute("UPDATE daily_ai_budget SET attempts=299 WHERE day=?", (day,))
    expanded.reserve()
    assert expanded.snapshot()["attempts"] == 300
    with pytest.raises(BudgetExceeded, match="daily_call_limit"):
        expanded.reserve()
    with pytest.raises(ValueError, match="invalid_local_budget"):
        PersistentDailyLedger(601, 5_000_000, path, day)


def test_expanded_call_cap_does_not_bypass_cost_cap():
    import pytest
    from app.llm.budget import LocalBudget, RESERVE_MICRO_USD, BudgetExceeded
    budget = LocalBudget(600, RESERVE_MICRO_USD)
    budget.reserve()
    with pytest.raises(BudgetExceeded, match="daily_cost_limit"):
        budget.reserve()


def test_demo_cap_600_preserves_300_calls_and_stops_at_600(tmp_path):
    import sqlite3,pytest
    from app.llm.budget import PersistentDailyLedger,BudgetExceeded
    path=str(tmp_path/"ledger.sqlite3");day="2026-12-02"
    prior=PersistentDailyLedger(300,8_000_000,path,day)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE daily_ai_budget SET attempts=300,reserved=12345,settled=12345 WHERE day=?",(day,))
    with pytest.raises(BudgetExceeded):prior.reserve()
    expanded=PersistentDailyLedger(600,8_000_000,path,day)
    assert expanded.snapshot()["attempts"]==300
    assert expanded.snapshot()["settled_micro_usd"]==12345
    expanded.reserve();expanded.settle(1,1)
    assert expanded.snapshot()["attempts"]==301
    with sqlite3.connect(path) as db:db.execute("UPDATE daily_ai_budget SET attempts=599 WHERE day=?",(day,))
    expanded.reserve()
    assert expanded.snapshot()["attempts"]==600
    with pytest.raises(BudgetExceeded,match="daily_call_limit"):expanded.reserve()


def test_paid_dialogue_disabled_by_default(monkeypatch):
    monkeypatch.delenv("HAKSAPICK_PAID_ENABLED", raising=False)
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", "test-only-token")
    with TestClient(create_app()) as client:
        response = client.post("/internal/haksapick/interpret",
            headers={"X-HaksaPick-Internal-Token": "test-only-token"},
            json={"message": "안녕", "preference_version": 0})
    assert response.status_code == 503
    assert response.json()["detail"] == "paid_dialogue_disabled"


def test_daily_budget_is_shared_until_korean_midnight(monkeypatch):
    monkeypatch.setenv("HAKSAPICK_DAILY_MAX_CALLS", "2")
    monkeypatch.setenv("HAKSAPICK_DAILY_BUDGET_USD", "1")
    now = [datetime(2026, 11, 27, 14, 59, tzinfo=timezone.utc)]
    budget = DailyBudget(lambda: now[0])
    first = budget.current()
    first.reserve()
    assert budget.current() is first
    assert budget.current().snapshot()["attempts"] == 1
    now[0] += timedelta(minutes=2)
    second = budget.current()
    assert second is not first and second.snapshot()["attempts"] == 0
    assert first.snapshot()["attempts"] == 1


def test_persistent_budget_survives_restart_and_kst_midnight(monkeypatch, tmp_path):
    from app.llm.budget import BudgetExceeded
    import pytest
    monkeypatch.setenv("HAKSAPICK_BUDGET_LEDGER_PATH", str(tmp_path / "ledger.sqlite3"))
    monkeypatch.setenv("HAKSAPICK_DAILY_MAX_CALLS", "2")
    monkeypatch.setenv("HAKSAPICK_DAILY_BUDGET_USD", "1")
    now = [datetime(2026, 11, 27, 14, 59, tzinfo=timezone.utc)]
    first = DailyBudget(lambda: now[0]).current()
    first.reserve()
    restarted = DailyBudget(lambda: now[0]).current()
    assert restarted.snapshot()["attempts"] == 1
    first.settle(100, 20)
    assert restarted.snapshot()["reserved_micro_usd"] == 300
    restarted.reserve()
    with pytest.raises(BudgetExceeded):
        DailyBudget(lambda: now[0]).current().reserve()
    now[0] += timedelta(minutes=2)
    assert DailyBudget(lambda: now[0]).current().snapshot()["attempts"] == 0
    assert restarted.snapshot()["attempts"] == 2


def test_persistent_budget_concurrent_reservations(monkeypatch, tmp_path):
    from app.llm.budget import BudgetExceeded
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv("HAKSAPICK_BUDGET_LEDGER_PATH", str(tmp_path / "ledger.sqlite3"))
    monkeypatch.setenv("HAKSAPICK_DAILY_MAX_CALLS", "2")
    monkeypatch.setenv("HAKSAPICK_DAILY_BUDGET_USD", "1")
    now = lambda: datetime(2026, 11, 27, tzinfo=timezone.utc)
    def reserve(_):
        try:
            DailyBudget(now).current().reserve()
            return True
        except BudgetExceeded:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(reserve, range(8))) == 2
    assert DailyBudget(now).current().snapshot()["attempts"] == 2


def test_budget_below_minimum_is_rejected(monkeypatch):
    import pytest
    monkeypatch.setenv("HAKSAPICK_DAILY_BUDGET_USD", "0.25")
    with pytest.raises(ValueError, match="invalid_daily_budget"):
        DailyBudget(lambda: datetime.now(timezone.utc)).current()


def test_health_checks_configuration_without_provider_call(monkeypatch, tmp_path):
    monkeypatch.delenv("HAKSAPICK_CORE_INTERNAL_TOKEN", raising=False)
    monkeypatch.setenv("HAKSAPICK_PAID_ENABLED", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("HAKSAPICK_BUDGET_LEDGER_PATH", str(tmp_path / "ledger.sqlite3"))
    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 503
        monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", "test-only-token")
        assert client.get("/health").json()["detail"] == "provider_not_configured"
        monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-a-real-secret")
        assert client.get("/health").json() == {"status": "ok"}


def test_daily_limit_reasons_are_distinct(tmp_path):
    from app.llm.budget import LocalBudget, PersistentDailyLedger, BudgetExceeded
    import pytest
    for constructor in (lambda calls,limit: LocalBudget(calls,limit),
                        lambda calls,limit: PersistentDailyLedger(calls,limit,str(tmp_path / f"{calls}.sqlite"),"2026-11-27")):
        one=constructor(1,1_000_000)
        one.reserve()
        with pytest.raises(BudgetExceeded,match="daily_call_limit"):
            one.reserve()
        cost=constructor(10,405_120)
        cost.reserve()
        with pytest.raises(BudgetExceeded,match="daily_cost_limit"):
            cost.reserve()


def test_budget_ledger_separates_settled_and_unresolved_and_migrates(tmp_path):
    import sqlite3
    from app.llm.budget import PersistentDailyLedger
    path=tmp_path/"old.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE daily_ai_budget(day TEXT PRIMARY KEY,attempts INTEGER,reserved INTEGER)")
        db.execute("INSERT INTO daily_ai_budget VALUES('2026-11-27',1,405120)")
    b=PersistentDailyLedger(5,2_000_000,str(path),"2026-11-27")
    assert b.snapshot()["unresolved_micro_usd"]==405120
    b.reserve()
    b.settle(100,20)
    assert b.snapshot()["settled_micro_usd"]==300
    assert b.snapshot()["unresolved_micro_usd"]==405120
