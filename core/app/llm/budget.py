"""Conservative, thread-safe local-session budget; no billing-service guarantee."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from threading import Lock
import os
import sqlite3
from contextlib import closing
from pathlib import Path

PINNED_MODEL = "claude-haiku-4-5-20251001"
# 200k input tokens at up to $2/MTok (cache-write upper pricing) + 1024 output at $5/MTok.
# No tools, cache or thinking explicitly enabled; reserve before each attempted inference.
RESERVE_MICRO_USD = 405120
MAX_OUTPUT_TOKENS = 1024
MAX_NOTICE_OUTPUT_TOKENS = 3072
MAX_RECOMMENDATION_OUTPUT_TOKENS = 8192


def reservation_for(max_output_tokens):
    if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= MAX_RECOMMENDATION_OUTPUT_TOKENS:
        raise ValueError("invalid_output_token_limit")
    return 400_000 + max_output_tokens * 5


class BudgetExceeded(RuntimeError):
    pass


class LocalBudget:
    def __init__(self, max_calls: int, micro_usd: int):
        if not 1 <= max_calls <= 600 or not RESERVE_MICRO_USD <= micro_usd <= 20_000_000:
            raise ValueError("invalid_local_budget")
        self.max_calls = max_calls
        self.limit = micro_usd
        self.calls = 0
        self.reserved = 0
        self.settled = 0
        self.lock = Lock()

    @classmethod
    def from_env(cls):
        try:
            dollars = Decimal(os.getenv("HAKSAPICK_LOCAL_BUDGET_USD", "1"))
            if not dollars.is_finite():
                raise ValueError()
            return cls(int(os.getenv("HAKSAPICK_LOCAL_MAX_CALLS", "20")), int(dollars * 1_000_000))
        except (ValueError, OverflowError, InvalidOperation):
            raise ValueError("invalid_local_budget") from None

    def reserve(self, *, max_output_tokens=MAX_OUTPUT_TOKENS):
        reservation = reservation_for(max_output_tokens)
        with self.lock:
            if self.calls >= self.max_calls:
                raise BudgetExceeded("daily_call_limit")
            if self.reserved + reservation > self.limit:
                raise BudgetExceeded("daily_cost_limit")
            self.calls += 1
            self.reserved += reservation

    def settle(self, input_tokens, output_tokens, *, max_output_tokens=MAX_OUTPUT_TOKENS):
        reservation = reservation_for(max_output_tokens)
        # Missing/invalid usage or failed request keeps the full reservation.
        if type(input_tokens) is not int or type(output_tokens) is not int:
            return
        if not 0 <= input_tokens <= 200_000 or not 0 <= output_tokens <= max_output_tokens:
            return
        with self.lock:
            cost = input_tokens * 2 + output_tokens * 5
            self.reserved -= reservation - cost
            self.settled += cost

    def snapshot(self):
        with self.lock:
            return {"attempts": self.calls, "max_calls": self.max_calls,
                    "reserved_micro_usd": self.reserved, "budget_micro_usd": self.limit,
                    "settled_micro_usd": self.settled, "unresolved_micro_usd": self.reserved-self.settled}

class PersistentDailyLedger(LocalBudget):
    """Same reservation contract, durable on a single host across restarts/processes.

    This legacy global-only class contains dates and aggregate counters. Production
    DailyBudget uses FairLedger with pseudonymous per-user counters (no raw IDs).
    SQLite transactions serialize concurrent reservations. Missing usage retains
    the reservation, and an unavailable ledger blocks paid calls.
    """
    def __init__(self, max_calls: int, micro_usd: int, path: str, day: str):
        super().__init__(max_calls, micro_usd)
        self.path = Path(path).expanduser().resolve()
        self.day = day
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS daily_ai_budget (
                day TEXT PRIMARY KEY, attempts INTEGER NOT NULL CHECK(attempts >= 0),
                reserved INTEGER NOT NULL CHECK(reserved >= 0),
                settled INTEGER NOT NULL DEFAULT 0 CHECK(settled >= 0))""")
            # Legacy reservations cannot be reconstructed; retain them conservatively.
            if "settled" not in {row[1] for row in db.execute("PRAGMA table_info(daily_ai_budget)")}:
                db.execute("ALTER TABLE daily_ai_budget ADD COLUMN settled INTEGER NOT NULL DEFAULT 0 CHECK(settled >= 0)")
            db.execute("INSERT OR IGNORE INTO daily_ai_budget(day,attempts,reserved,settled) VALUES (?, 0, 0, 0)", (day,))

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def reserve(self, *, max_output_tokens=MAX_OUTPUT_TOKENS):
        reservation = reservation_for(max_output_tokens)
        with closing(self._connect()) as db, db:
            result = db.execute("""UPDATE daily_ai_budget
                SET attempts=attempts+1, reserved=reserved+?
                WHERE day=? AND attempts<? AND reserved+?<=?""",
                (reservation, self.day, self.max_calls, reservation, self.limit))
            if result.rowcount != 1:
                row=db.execute("SELECT attempts,reserved FROM daily_ai_budget WHERE day=?", (self.day,)).fetchone()
                if row is None:
                    raise RuntimeError("budget_ledger_missing")
                raise BudgetExceeded("daily_call_limit" if row[0]>=self.max_calls else "daily_cost_limit")

    def settle(self, input_tokens, output_tokens, *, max_output_tokens=MAX_OUTPUT_TOKENS):
        reservation = reservation_for(max_output_tokens)
        if type(input_tokens) is not int or type(output_tokens) is not int:
            return
        if not 0 <= input_tokens <= 200_000 or not 0 <= output_tokens <= max_output_tokens:
            return
        cost = input_tokens * 2 + output_tokens * 5
        refund = reservation - cost
        with closing(self._connect()) as db, db:
            result = db.execute("""UPDATE daily_ai_budget SET reserved=reserved-?, settled=settled+?
                WHERE day=? AND reserved-settled>=?""", (refund, cost, self.day, reservation))
            if result.rowcount != 1:
                raise RuntimeError("budget_ledger_inconsistent")

    def snapshot(self):
        with closing(self._connect()) as db:
            row = db.execute("SELECT attempts,reserved,settled FROM daily_ai_budget WHERE day=?",
                             (self.day,)).fetchone()
        if row is None:
            raise RuntimeError("budget_ledger_missing")
        return {"attempts": row[0], "max_calls": self.max_calls,
                "reserved_micro_usd": row[1], "budget_micro_usd": self.limit,
                "settled_micro_usd": row[2], "unresolved_micro_usd": row[1]-row[2]}


class DailyBudget:
    """Single-process KST-day limit shared by paid dialogue and recommendation.

    Set HAKSAPICK_BUDGET_LEDGER_PATH to persist counters on one host. Without
    it, limits are in-memory (tests/development). A previous day's in-flight
    request settles its old budget.
    """
    def __init__(self, clock):
        self.clock = clock
        self.lock = Lock()
        self.day = None
        self.budget = None

    def current(self):
        from datetime import timezone, timedelta
        with self.lock:
            day = self.clock().astimezone(timezone(timedelta(hours=9))).date()
            if self.budget is None or self.day != day:
                try:
                    dollars = Decimal(os.getenv("HAKSAPICK_DAILY_BUDGET_USD", "1"))
                    if not dollars.is_finite():
                        raise ValueError()
                    calls = int(os.getenv("HAKSAPICK_DAILY_MAX_CALLS", "20"))
                    path = os.getenv("HAKSAPICK_BUDGET_LEDGER_PATH", "").strip()
                    from app.llm.fair_budget import FairLedger
                    if path:
                        Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
                    budget = FairLedger(calls, int(dollars * 1_000_000), path, day.isoformat())
                except (ValueError, OverflowError, InvalidOperation):
                    raise ValueError("invalid_daily_budget") from None
                self.budget, self.day = budget, day
            return self.budget

    def for_user(self, owner):
        try:
            calls = int(os.getenv('HAKSAPICK_USER_DAILY_MAX_CALLS', '5'))
            dollars = Decimal(os.getenv('HAKSAPICK_USER_DAILY_BUDGET_USD', '0.5'))
            if not dollars.is_finite():
                raise ValueError()
            return self.current().for_user(owner, calls, int(dollars * 1_000_000))
        except (ValueError, OverflowError, InvalidOperation):
            raise ValueError('invalid_user_daily_budget') from None
