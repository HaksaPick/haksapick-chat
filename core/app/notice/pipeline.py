"""Read-only B-internal recommendation workflow; no HTTP/DB side effects."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from typing import Literal, Protocol, TypedDict

from app.llm.budget import (
    LocalBudget, BudgetExceeded, MAX_NOTICE_OUTPUT_TOKENS, MAX_RECOMMENDATION_OUTPUT_TOKENS, reservation_for,
)
from app.notice.analysis import NoticeAnalysisError, NoticeInterpreter, analyze_notice, content_digest, validate_interpretation
from app.notice.candidates import MAX_CANDIDATES
from app.notice.retrieval import (DEFAULT_RETRIEVAL, STRATEGIES, RetrievalStrategy,
                                  rank_for_recommendation)
from app.notice.recommendation import apply_policy, recommendation_sort_key, validate_request
from app.telemetry import record
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeAnalysis, NoticeInput
from app.schemas.recommendation import (
    AcademicProfile, RecommendationInput, RecommendationJudgment, RecommendationResult,
)


class RecommendationInterpreter(Protocol):
    def interpret(self, request: RecommendationInput) -> RecommendationJudgment: ...


@dataclass(frozen=True)
class PipelineFailure:
    notice_id: str
    notice_version: str
    content_sha256: str
    preference_version: int
    source_url: str | None
    stage: Literal["analysis", "recommendation"]
    reason: Literal["analysis_failed", "recommendation_failed", "budget_blocked"]
    primary_bucket: Literal["analysis_error"] = "analysis_error"


@dataclass(frozen=True)
class BatchResult:
    preference_version: int
    evaluated_at: datetime
    input_count: int
    duplicate_count: int
    results: tuple[RecommendationResult, ...]
    failures: tuple[PipelineFailure, ...]
    cache_hits: int
    analysis_attempts: int
    recommendation_attempts: int
    budget_before: dict | None
    budget_after: dict | None
    retrieval_requested: RetrievalStrategy
    retrieval_used: RetrievalStrategy
    retrieval_positive_count: int
    retrieval_fallback_reason: str | None
    common_analyses: tuple[NoticeAnalysis, ...] = ()

    @property
    def total(self):
        return len(self.results) + len(self.failures)


class ItemState(TypedDict, total=False):
    notice: NoticeInput
    preferences: ConfirmedPreferences
    profile: AcademicProfile
    version: int
    now: datetime
    analysis: NoticeAnalysis
    supplied_analysis: NoticeAnalysis
    result: RecommendationResult
    failure: PipelineFailure
    cache_hit: bool
    analysis_attempted: bool
    recommendation_attempted: bool


_BUCKET_ORDER = {name: i for i, name in enumerate(
    ("recommend", "review", "ineligible", "past", "excluded", "not_relevant"))}


class RecommendationPipeline:
    """One instance per trusted corpus and analysis revision.

    Bounded common-analysis cache only; no user-specific result cache. Not an
    authorization boundary. Backend must supply authorized notices and confirmed
    settings. Never share a cache across differently authorized notice corpora.
    """

    def __init__(self, notice_interpreter: NoticeInterpreter,
                 recommendation_interpreter: RecommendationInterpreter, *,
                 analysis_revision: str, engine: Literal["basic", "langgraph"] = "langgraph",
                 cache_capacity: int = 100, budget: LocalBudget | None = None,
                 retrieval_strategy: RetrievalStrategy = DEFAULT_RETRIEVAL):
        if not isinstance(analysis_revision, str) or not analysis_revision.strip() or len(analysis_revision) > 256:
            raise ValueError("invalid_analysis_revision")
        if type(cache_capacity) is not int or not 0 <= cache_capacity <= 100:
            raise ValueError("invalid_cache_capacity")
        if engine not in {"basic", "langgraph"}:
            raise ValueError("invalid_workflow_engine")
        if budget is not None and not isinstance(budget, LocalBudget):
            raise ValueError("invalid_pipeline_budget")
        for adapter in (notice_interpreter, recommendation_interpreter):
            adapter_budget = getattr(adapter, "budget", None)
            if adapter_budget is not None and (budget is None or (adapter_budget is not budget and getattr(adapter_budget, 'parent', None) is not budget)):
                raise ValueError("shared_pipeline_budget_required")
        if retrieval_strategy not in STRATEGIES:
            raise ValueError("invalid_retrieval_strategy")
        self._retrieval_strategy = retrieval_strategy
        self._notice_interpreter = notice_interpreter
        self._recommendation_interpreter = recommendation_interpreter
        self._analysis_revision = analysis_revision
        self._capacity = cache_capacity
        self._budget = budget
        self._cache: OrderedDict[tuple, NoticeAnalysis] = OrderedDict()
        self._lock = Lock()
        self._graph = self._build_graph() if engine == "langgraph" else None

    @property
    def analysis_revision(self):
        return self._analysis_revision

    def _key(self, notice):
        digest = content_digest(notice)
        return (self._analysis_revision, notice.notice_id,
                notice.version or "sha256:" + digest, digest,
                notice.published_at.isoformat() if notice.published_at is not None else None)

    def _get(self, key):
        with self._lock:
            value = self._cache.get(key)
            if value is not None:
                self._cache.move_to_end(key)
            return value

    def _put(self, key, analysis):
        if not self._capacity:
            return
        with self._lock:
            self._cache[key] = analysis
            self._cache.move_to_end(key)
            while len(self._cache) > self._capacity:
                self._cache.popitem(last=False)

    def clear_cache(self):
        with self._lock:
            self._cache.clear()

    def _budget_blocked(self, adapter, output_tokens):
        # Advisory early stop. Provider adapters still reserve atomically before
        # inference; concurrent calls cannot bypass the real budget guard.
        if self._budget is None or getattr(adapter, "budget", None) is not self._budget:
            return False
        snap = self._budget.snapshot()
        return (snap["attempts"] >= snap["max_calls"] or
                snap["reserved_micro_usd"] + reservation_for(output_tokens) > snap["budget_micro_usd"])

    def _failure(self, state, stage, reason):
        n = state["notice"]
        digest = content_digest(n)
        return PipelineFailure(n.notice_id, n.version or "sha256:" + digest, digest,
                               state["version"], n.source_url, stage, reason)

    def _analyze(self, state: ItemState) -> dict:
        n = state["notice"]
        key = self._key(n)
        cached = state.get("supplied_analysis")
        if cached is not None:
            try:
                cached = NoticeAnalysis.model_validate(cached)
                if (cached.notice_id != n.notice_id or cached.notice_version != key[2]
                        or cached.content_sha256 != key[3] or cached.source_url != n.source_url
                        or cached.published_at != n.published_at):
                    raise ValueError("cached_source_mismatch")
                validate_interpretation(n, cached.interpretation)
                return {"analysis": cached, "cache_hit": True}
            except ValueError:
                # Corrupt/stale cache is a miss, never an authoritative judgment.
                pass
        cached = self._get(key)
        if cached is not None:
            return {"analysis": cached, "cache_hit": True}
        if self._budget_blocked(self._notice_interpreter, MAX_NOTICE_OUTPUT_TOKENS):
            return {"failure": self._failure(state, "analysis", "budget_blocked")}
        try:
            analysis = analyze_notice(n, self._notice_interpreter)
            self._put(key, analysis)
            return {"analysis": analysis, "analysis_attempted": True}
        except Exception as exc:
            # Stable code allowlist; no source text, raw error, or user information.
            known = {"notice_id_mismatch", "evidence_not_in_source", "deadline_text_not_in_evidence",
                     "deadline_date_not_supported", "deadline_time_not_supported", "deadline_time_ambiguous",
                     "invalid_source_date", "invalid_source_time", "invalid_analysis", "interpreter_failed",
                     "invalid_notice", "notice_context_limit"}
            code = str(exc) if isinstance(exc, NoticeAnalysisError) and str(exc) in known else "other"
            record("recommendation", "notice_analysis_validation", "error", reason=code)
            return {"failure": self._failure(state, "analysis", "analysis_failed"),
                    "analysis_attempted": True}

    def _recommend(self, state: ItemState) -> dict:
        attempted = False
        try:
            request = RecommendationInput(
                notice=state["notice"], analysis=state["analysis"],
                preference_version=state["version"],
                confirmed_preferences=state["preferences"].model_copy(deep=True),
                academic_profile=state["profile"],
            )
            # Recheck source binding/evidence even on cache hits, before paid work.
            validate_request(request)
            if self._budget_blocked(self._recommendation_interpreter, MAX_RECOMMENDATION_OUTPUT_TOKENS):
                return {"failure": self._failure(state, "recommendation", "budget_blocked")}
            attempted = True
            raw = self._recommendation_interpreter.interpret(request.model_copy(deep=True))
            result = apply_policy(request, raw, state["now"])
            return {"result": result, "recommendation_attempted": True}
        except BudgetExceeded:
            # Keep already paid analyses and results; only this notice is blocked.
            return {"failure": self._failure(state, "recommendation", "budget_blocked")}
        except Exception as exc:
            from app.notice.recommendation import RecommendationError
            known = {"analysis_source_mismatch", "condition_coverage_mismatch", "judgment_notice_mismatch",
                     "judgment_evidence_not_in_source", "missing_profile_fact", "eligibility_without_stated_requirements",
                     "eligibility_not_applicable_mismatch", "eligibility_requirement_evidence_required",
                     "relevance_condition_conflict", "condition_conflict_without_conditions"}
            code = str(exc) if isinstance(exc, RecommendationError) and str(exc) in known else "other"
            record("recommendation", "personalization_validation", "error", reason=code)
            return {"failure": self._failure(state, "recommendation", "recommendation_failed"),
                    "recommendation_attempted": attempted}

    def _build_graph(self):
        from langgraph.graph import END, START, StateGraph

        graph = StateGraph(ItemState)
        graph.add_node("common_analysis", self._analyze)
        graph.add_node("personalize_and_validate", self._recommend)
        graph.add_edge(START, "common_analysis")
        graph.add_conditional_edges("common_analysis",
                                    lambda state: "failed" if "failure" in state else "ready",
                                    {"failed": END, "ready": "personalize_and_validate"})
        graph.add_edge("personalize_and_validate", END)
        return graph.compile()

    def _run_item(self, state):
        if self._graph is not None:
            from langsmith import tracing_context
            with tracing_context(enabled=False):
                return self._graph.invoke(state, {"recursion_limit": 8})
        state = {**state, **self._analyze(state)}
        return state if "failure" in state else {**state, **self._recommend(state)}

    def run(self, notices: list[NoticeInput] | tuple[NoticeInput, ...], *,
            confirmed_preferences: ConfirmedPreferences, preference_version: int,
            academic_profile: AcademicProfile, now: datetime,
            supplied_analyses: dict[str, NoticeAnalysis] | None = None) -> BatchResult:
        # Batch envelope errors are rejected before any interpreter invocation.
        if type(preference_version) is not int or preference_version < 0:
            raise ValueError("invalid_preference_version")
        if not isinstance(now, datetime) or now.utcoffset() is None:
            raise ValueError("timezone_required")
        if not isinstance(notices, (list, tuple)) or len(notices) > MAX_CANDIDATES:
            raise ValueError("candidate_batch_limit")
        prefs = ConfirmedPreferences.model_validate(confirmed_preferences).model_copy(deep=True)
        profile = AcademicProfile.model_validate(academic_profile)
        if any(not c.condition_id.strip() or not c.text.strip() for c in prefs.conditions):
            raise ValueError("blank_condition")
        unique = {}
        for raw in notices:
            n = NoticeInput.model_validate(raw)
            old = unique.get(n.notice_id)
            if old is not None and old != n:
                # Never choose an arbitrary version when the source is inconsistent.
                raise ValueError("conflicting_notice_versions")
            unique[n.notice_id] = n
        ranked = rank_for_recommendation(tuple(unique.values()), prefs,
                                         strategy=self._retrieval_strategy)
        before = self._budget.snapshot() if self._budget else None
        results, failures, common_analyses = [], [], []
        hits = analysis_attempts = recommendation_attempts = 0
        for candidate in ranked.notices:
            item = {
                "notice": candidate, "preferences": prefs,
                "profile": profile, "version": preference_version, "now": now,
            }
            supplied = (supplied_analyses or {}).get(candidate.notice_id)
            if supplied is not None:
                item["supplied_analysis"] = supplied
            state = self._run_item(item)
            if "analysis" in state:
                common_analyses.append(state["analysis"])
            hits += bool(state.get("cache_hit"))
            analysis_attempts += bool(state.get("analysis_attempted"))
            recommendation_attempts += bool(state.get("recommendation_attempted"))
            if "failure" in state:
                failures.append(state["failure"])
            else:
                results.append(state["result"])
        results.sort(key=lambda r: (_BUCKET_ORDER[r.primary_bucket], recommendation_sort_key(r)))
        return BatchResult(
            preference_version, now, len(notices), len(notices) - len(unique),
            tuple(results), tuple(failures), hits, analysis_attempts, recommendation_attempts,
            before, self._budget.snapshot() if self._budget else None,
            ranked.requested, ranked.used, ranked.positive_count, ranked.fallback_reason,
            tuple(common_analyses),
        )


def build_claude_pipeline(*, budget: LocalBudget,
                          personal_budget: LocalBudget | None = None,
                          adapter: Literal["langchain", "sdk"] = "langchain",
                          engine: Literal["langgraph", "basic"] = "langgraph",
                          cache_capacity: int = 100,
                          retrieval_strategy: RetrievalStrategy = DEFAULT_RETRIEVAL) -> RecommendationPipeline:
    """Explicit provider/workflow selection; no fallback paid call."""
    from app.notice.claude import (
        LangChainClaudeNoticeInterpreter, DirectClaudeNoticeInterpreter, PROMPT_SHA256,
    )
    from app.notice.recommendation_claude import (
        LangChainClaudeRecommendationInterpreter, DirectClaudeRecommendationInterpreter,
    )
    from app.llm.budget import PINNED_MODEL

    if not isinstance(budget, LocalBudget):
        raise ValueError("shared_pipeline_budget_required")
    pairs = {
        "langchain": (LangChainClaudeNoticeInterpreter, LangChainClaudeRecommendationInterpreter),
        "sdk": (DirectClaudeNoticeInterpreter, DirectClaudeRecommendationInterpreter),
    }
    if adapter not in pairs:
        raise ValueError("invalid_pipeline_adapter")
    common, personal = pairs[adapter]
    return RecommendationPipeline(common(budget=budget), personal(budget=personal_budget if personal_budget is not None else budget),
                                  analysis_revision=f"{PINNED_MODEL}:{PROMPT_SHA256}:notice-v4:{adapter}",
                                  engine=engine, cache_capacity=cache_capacity, budget=budget,
                                  retrieval_strategy=retrieval_strategy)
