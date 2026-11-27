"""Conservative, thread-safe local-session budget; no billing-service guarantee."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from threading import Lock
import os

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
        if not 1 <= max_calls <= 200 or not RESERVE_MICRO_USD <= micro_usd <= 20_000_000:
            raise ValueError("invalid_local_budget")
        self.max_calls = max_calls
        self.limit = micro_usd
        self.calls = 0
        self.reserved = 0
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
            if self.calls >= self.max_calls or self.reserved + reservation > self.limit:
                raise BudgetExceeded("local_session_budget")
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
            self.reserved -= reservation - (input_tokens * 2 + output_tokens * 5)

    def snapshot(self):
        with self.lock:
            return {"attempts": self.calls, "max_calls": self.max_calls,
                    "reserved_micro_usd": self.reserved, "budget_micro_usd": self.limit}
