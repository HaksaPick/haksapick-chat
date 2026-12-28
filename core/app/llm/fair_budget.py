"""Atomic global + pseudonymous per-user accounting. No provider payloads or raw IDs."""
import hashlib
import hmac
import os
import sqlite3
from threading import Lock

from app.llm.budget import LocalBudget, BudgetExceeded, MAX_OUTPUT_TOKENS, reservation_for


class FairLedger(LocalBudget):
    def __init__(self, calls, limit, path, day):
        super().__init__(calls, limit)
        self.day = day
        self.lock = Lock()
        self.db = sqlite3.connect(path or ':memory:', timeout=10, check_same_thread=False)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.db.execute('CREATE TABLE IF NOT EXISTS daily_ai_budget (day TEXT PRIMARY KEY, attempts INTEGER NOT NULL CHECK(attempts>=0), reserved INTEGER NOT NULL CHECK(reserved>=0), settled INTEGER NOT NULL DEFAULT 0 CHECK(settled>=0))')
            if 'settled' not in {r[1] for r in self.db.execute('PRAGMA table_info(daily_ai_budget)')}:
                self.db.execute('ALTER TABLE daily_ai_budget ADD COLUMN settled INTEGER NOT NULL DEFAULT 0')
            self.db.execute('CREATE TABLE IF NOT EXISTS ai_budget_metadata (name TEXT PRIMARY KEY, value BLOB NOT NULL)')
            self.db.execute("INSERT OR IGNORE INTO ai_budget_metadata VALUES ('subject_seed', ?)", (os.urandom(32),))
            self.seed = self.db.execute("SELECT value FROM ai_budget_metadata WHERE name='subject_seed'").fetchone()[0]
            self.db.execute('CREATE TABLE IF NOT EXISTS user_ai_budget (day TEXT NOT NULL, subject TEXT NOT NULL, attempts INTEGER NOT NULL CHECK(attempts>=0), reserved INTEGER NOT NULL CHECK(reserved>=0), settled INTEGER NOT NULL CHECK(settled>=0), PRIMARY KEY(day,subject))')
            self.db.execute('INSERT OR IGNORE INTO daily_ai_budget VALUES (?,0,0,0)', (day,))

    def for_user(self, owner, calls, limit):
        # Seed persists with the ledger: restarts/token rotation do not reset identity.
        subject = hmac.new(self.seed, owner.encode('utf-8'), hashlib.sha256).hexdigest()
        return UserBudget(self, subject, calls, limit)

    def _row(self, subject=None):
        if subject is None:
            row = self.db.execute('SELECT attempts,reserved,settled FROM daily_ai_budget WHERE day=?', (self.day,)).fetchone()
            if row is None:
                raise RuntimeError('budget_ledger_missing')
            return row
        return self.db.execute('SELECT attempts,reserved,settled FROM user_ai_budget WHERE day=? AND subject=?', (self.day,subject)).fetchone() or (0,0,0)

    def _check(self, row, calls, limit, amount, prefix=''):
        if row[0] >= calls:
            raise BudgetExceeded(prefix + 'daily_call_limit')
        if row[1] + amount > limit:
            raise BudgetExceeded(prefix + 'daily_cost_limit')

    def check_user(self, user, max_output_tokens=MAX_OUTPUT_TOKENS):
        with self.lock:
            self._check(self._row(user.subject), user.max_calls, user.limit,
                        reservation_for(max_output_tokens), 'user_')

    def reserve(self, *, max_output_tokens=MAX_OUTPUT_TOKENS, user=None):
        amount = reservation_for(max_output_tokens)
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self._check(self._row(), self.max_calls, self.limit, amount)
            if user is not None:
                self._check(self._row(user.subject), user.max_calls, user.limit, amount, 'user_')
                self.db.execute('INSERT OR IGNORE INTO user_ai_budget VALUES (?,?,0,0,0)', (self.day,user.subject))
                self.db.execute('UPDATE user_ai_budget SET attempts=attempts+1,reserved=reserved+? WHERE day=? AND subject=?', (amount,self.day,user.subject))
            self.db.execute('UPDATE daily_ai_budget SET attempts=attempts+1,reserved=reserved+? WHERE day=?', (amount,self.day))

    def settle(self, input_tokens, output_tokens, *, max_output_tokens=MAX_OUTPUT_TOKENS, user=None):
        if type(input_tokens) is not int or type(output_tokens) is not int:
            return
        if not 0 <= input_tokens <= 200_000 or not 0 <= output_tokens <= max_output_tokens:
            return
        amount = reservation_for(max_output_tokens)
        cost = input_tokens * 2 + output_tokens * 5
        with self.lock, self.db:
            self.db.execute('BEGIN IMMEDIATE')
            rows = [self._row()] + ([self._row(user.subject)] if user is not None else [])
            if any(r[1]-r[2] < amount for r in rows):
                raise RuntimeError('budget_ledger_inconsistent')
            self.db.execute('UPDATE daily_ai_budget SET reserved=reserved-?,settled=settled+? WHERE day=?', (amount-cost,cost,self.day))
            if user is not None:
                self.db.execute('UPDATE user_ai_budget SET reserved=reserved-?,settled=settled+? WHERE day=? AND subject=?', (amount-cost,cost,self.day,user.subject))

    def snapshot(self):
        # Telemetry exposes global totals only, never even pseudonymous identifiers.
        with self.lock:
            row = self._row()
            return dict(attempts=row[0], max_calls=self.max_calls, reserved_micro_usd=row[1],
                        budget_micro_usd=self.limit, settled_micro_usd=row[2], unresolved_micro_usd=row[1]-row[2])


class UserBudget(LocalBudget):
    def __init__(self, parent, subject, calls, limit):
        super().__init__(calls, limit)
        self.parent, self.subject = parent, subject

    def reserve(self, *, max_output_tokens=MAX_OUTPUT_TOKENS):
        self.parent.reserve(max_output_tokens=max_output_tokens, user=self)

    def settle(self, input_tokens, output_tokens, *, max_output_tokens=MAX_OUTPUT_TOKENS):
        self.parent.settle(input_tokens, output_tokens, max_output_tokens=max_output_tokens, user=self)

    def snapshot(self):
        return self.parent.snapshot()
