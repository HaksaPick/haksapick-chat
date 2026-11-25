"""Sparse TF-IDF cosine retrieval without a neural model or new dependency."""
from __future__ import annotations

from collections import Counter, defaultdict
import math
from types import MappingProxyType

from app.notice.bm25 import BM25Candidate, MAX_CORPUS_CHARS, Tokenizer, tokenize
from app.notice.metadata import MAX_INDEX_NOTICES
from app.notice.query_expansion import include_conditions
from app.schemas.dialogue import ConfirmedPreferences
from app.schemas.notice import NoticeInput


class TfidfIndex:
    def __init__(self, notices, *, tokenizer: Tokenizer = "char_bigram"):
        if tokenizer not in {"word", "char_bigram"}:
            raise ValueError("invalid_tfidf_tokenizer")
        if not isinstance(notices, (tuple, list)) or len(notices) > MAX_INDEX_NOTICES:
            raise ValueError("tfidf_corpus_limit")
        self._notices = tuple(NoticeInput.model_validate(n) for n in notices)
        if len({n.notice_id for n in self._notices}) != len(self._notices):
            raise ValueError("duplicate_notice_id")
        if sum(len(n.title or "") + len(n.content) for n in self._notices) > MAX_CORPUS_CHARS:
            raise ValueError("tfidf_corpus_chars_limit")
        self._mode = tokenizer
        counts = [Counter(tokenize((n.title or "") + "\n" + n.content, tokenizer))
                  for n in self._notices]
        df = Counter(t for row in counts for t in row)
        self._idf = MappingProxyType({t: 1 + math.log((1 + len(counts))/(1 + freq))
                                      for t, freq in df.items()})
        postings = defaultdict(list)
        for i, count in enumerate(counts):
            for term, weight in self._vector(count).items():
                postings[term].append((i, weight))
        self._postings = MappingProxyType({term: tuple(values) for term, values in postings.items()})

    def _vector(self, counts):
        weights = {t: (1 + math.log(counts[t])) * self._idf[t]
                   for t in sorted(counts) if t in self._idf}
        norm = math.sqrt(sum(w*w for w in weights.values()))
        return {t: w/norm for t, w in weights.items()} if norm else {}

    def rank(self, preferences: ConfirmedPreferences) -> tuple[BM25Candidate, ...]:
        queries = []
        for condition in include_conditions(preferences):
            scores = defaultdict(float)
            for term, weight in self._vector(Counter(tokenize(condition.text, self._mode))).items():
                for i, doc_weight in self._postings[term]:
                    scores[i] += weight * doc_weight
            queries.append((condition.condition_id, scores))
        candidates = []
        for i, notice in enumerate(self._notices):
            parts = tuple((cid, min(1.0, scores.get(i, 0.0))) for cid, scores in queries)
            candidates.append(BM25Candidate(notice, max((v for _, v in parts), default=0.0), parts))
        return tuple(sorted(candidates, key=lambda row: (-row.score, row.notice.notice_id)))
