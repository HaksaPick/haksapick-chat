"""Dependency-free indexed BM25 for controlled retrieval comparison."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import re
from types import MappingProxyType
from typing import Literal
import unicodedata

from app.notice.metadata import MAX_INDEX_NOTICES
from app.schemas.dialogue import ConfirmedPreferences
from app.notice.query_expansion import (ALIAS_WEIGHT, QueryExpansion, include_conditions,
                                        validate_expansions)
from app.schemas.notice import NoticeInput

Tokenizer = Literal["word", "char_bigram"]
MAX_CORPUS_CHARS = 2_000_000
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


def tokenize(text: str, mode: Tokenizer) -> tuple[str, ...]:
    if mode not in {"word", "char_bigram"}:
        raise ValueError("invalid_bm25_tokenizer")
    words = _TOKEN.findall(unicodedata.normalize("NFKC", text).casefold())
    if mode == "word":
        return tuple(words)
    return tuple(piece for word in words for piece in
                 ([word] if len(word) == 1 else
                  [word[i:i+2] for i in range(len(word)-1)]))


@dataclass(frozen=True)
class BM25Candidate:
    notice: NoticeInput
    score: float
    condition_scores: tuple[tuple[str, float], ...]


class BM25Index:
    """Immutable corpus snapshot. Rebuild on a corpus revision; no DB or LLM."""
    def __init__(self, notices: list[NoticeInput] | tuple[NoticeInput, ...], *,
                 tokenizer: Tokenizer = "word", k1: float = 1.2, b: float = 0.75):
        if tokenizer not in {"word", "char_bigram"}:
            raise ValueError("invalid_bm25_tokenizer")
        if not (type(k1) in {int, float} and type(b) in {int, float}
                and math.isfinite(k1) and math.isfinite(b) and k1 > 0 and 0 <= b <= 1):
            raise ValueError("invalid_bm25_parameters")
        if not isinstance(notices, (list, tuple)) or len(notices) > MAX_INDEX_NOTICES:
            raise ValueError("bm25_corpus_limit")
        data = tuple(NoticeInput.model_validate(n) for n in notices)
        if len({n.notice_id for n in data}) != len(data):
            raise ValueError("duplicate_notice_id")
        if sum(len(n.title or "") + len(n.content) for n in data) > MAX_CORPUS_CHARS:
            raise ValueError("bm25_corpus_chars_limit")
        self._mode, self._k1, self._b = tokenizer, float(k1), float(b)
        self._notices = data
        lengths = []
        postings = defaultdict(list)
        for i, n in enumerate(data):
            terms = tokenize((n.title or "") + "\n" + n.content, tokenizer)
            lengths.append(len(terms))
            for term, tf in Counter(terms).items():
                postings[term].append((i, tf))
        self._avgdl = sum(lengths) / len(lengths) if lengths else 0.0
        self._lengths = tuple(lengths)
        self._postings = MappingProxyType({term: tuple(items) for term, items in postings.items()})

    @property
    def size(self):
        return len(self._notices)

    def _scores(self, query: str) -> dict[int, float]:
        scores = defaultdict(float)
        if not self._avgdl:
            return {}
        # Unique query tokens; repeated wording must not multiply a condition.
        for term in sorted(set(tokenize(query, self._mode))):
            posting = self._postings.get(term, ())
            if not posting:
                continue
            df = len(posting)
            idf = math.log1p((self.size - df + 0.5) / (df + 0.5))
            for i, tf in posting:
                norm = self._k1 * (1 - self._b + self._b * self._lengths[i] / self._avgdl)
                scores[i] += idf * tf * (self._k1 + 1) / (tf + norm)
        return dict(scores)

    def rank(self, preferences: ConfirmedPreferences, *,
             expansions: tuple[QueryExpansion, ...] = ()) -> tuple[BM25Candidate, ...]:
        conditions = include_conditions(preferences)
        aliases = validate_expansions(conditions, expansions)
        # Original query stays intact; alias scores cannot accumulate without bound.
        queries = []
        for c in conditions:
            scores = self._scores(c.text)
            for alias in aliases.get(c.condition_id, ()):
                for i, score in self._scores(alias).items():
                    scores[i] = max(scores.get(i, 0.0), ALIAS_WEIGHT * score)
            queries.append((c.condition_id, scores))
        candidates = []
        for i, notice in enumerate(self._notices):
            parts = tuple((cid, scores.get(i, 0.0)) for cid, scores in queries)
            candidates.append(BM25Candidate(notice, max((v for _, v in parts), default=0.0), parts))
        # Keep all candidates for experiments. Stable ID tie-break, not source order.
        return tuple(sorted(candidates, key=lambda row: (-row.score, row.notice.notice_id)))
