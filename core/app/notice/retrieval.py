"""B-internal interchangeable ranking; never discard an authorized notice.

The caller owns authorization and metadata scope. Scores are strategy-local
ranking hints, not probabilities or final relevance decisions.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.notice.bm25 import BM25Index, MAX_CORPUS_CHARS
from app.notice.candidates import rank_candidates
from app.notice.query_expansion import dictionary_expand
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeInput

RetrievalStrategy = Literal["keyword", "bm25_bigram", "bm25_dictionary_bigram"]
DEFAULT_RETRIEVAL: RetrievalStrategy = "bm25_dictionary_bigram"
STRATEGIES = ("keyword", "bm25_bigram", "bm25_dictionary_bigram")


@dataclass(frozen=True)
class RetrievalRanking:
    requested: RetrievalStrategy
    used: RetrievalStrategy
    notices: tuple[NoticeInput, ...]
    positive_count: int
    fallback_reason: Literal["corpus_chars_limit"] | None = None


def rank_for_recommendation(notices: tuple[NoticeInput, ...],
                            preferences: ConfirmedPreferences, *,
                            strategy: RetrievalStrategy = DEFAULT_RETRIEVAL) -> RetrievalRanking:
    if strategy not in STRATEGIES:
        raise ValueError("invalid_retrieval_strategy")
    # Preserve the existing batch size, duplicate and condition validation.
    lexical = rank_candidates(notices, preferences)
    used = strategy
    fallback = None
    if strategy != "keyword" and sum(
            len(r.notice.title or "") + len(r.notice.content) for r in lexical
    ) > MAX_CORPUS_CHARS:
        # BM25's index cap is narrower than the existing pipeline envelope.
        # Keep the old behavior and report the downgrade rather than drop data.
        used, fallback = "keyword", "corpus_chars_limit"
    if used == "keyword":
        return RetrievalRanking(strategy, used, tuple(r.notice for r in lexical),
                                sum(bool(r.include_matches) for r in lexical), fallback)
    index = BM25Index(tuple(r.notice for r in lexical), tokenizer="char_bigram")
    expansions = dictionary_expand(preferences) if used == "bm25_dictionary_bigram" else ()
    ranked = index.rank(preferences, expansions=expansions)
    return RetrievalRanking(strategy, used, tuple(r.notice for r in ranked),
                            sum(r.score > 0 for r in ranked))
