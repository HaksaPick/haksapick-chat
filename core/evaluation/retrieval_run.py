"""Offline retrieval comparison on unchanged synthetic candidate evaluation v1."""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import time

from app.notice.bm25 import BM25Index
from app.notice.candidates import rank_candidates
from app.schemas.dialogue import ConfirmedPreferences
from evaluation.candidate_run import load_cases, RESULTS

KS = (3, 5, 10)


def metrics(selected, gold):
    hits = len(set(selected) & gold)
    dcg = sum(1 / math.log2(i + 2) for i, nid in enumerate(selected) if nid in gold)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(selected), len(gold))))
    return {"hits": hits, "expected": len(gold), "selected": len(selected),
            "recall": hits / len(gold) if gold else None, "precision": hits / len(selected) if selected else None,
            # A relevant query with no retrieved documents is a miss, not undefined.
            "ndcg": dcg / ideal if ideal else (0.0 if gold else None),
            "missed": sorted(gold - set(selected)), "selected_ids": selected}


def compare(notices, cases, *, extended=False, claude_plans=None):
    indexes, build_ms = {}, {}
    for mode in ("word", "char_bigram"):
        start = time.perf_counter()
        indexes[mode] = BM25Index(notices, tokenizer=mode)
        build_ms[mode] = round((time.perf_counter() - start) * 1000, 4)
    if extended:
        from app.notice.tfidf import TfidfIndex
        from app.notice.query_expansion import dictionary_expand
        tfidf_indexes = {}
        for mode in indexes:
            start = time.perf_counter()
            tfidf_indexes[mode] = TfidfIndex(notices, tokenizer=mode)
            build_ms['tfidf_' + mode] = round((time.perf_counter() - start) * 1000, 4)
    rows = []
    for case in cases:
        prefs = ConfirmedPreferences.model_validate({"conditions": case["conditions"]})
        gold = set(case["relevant_notice_ids"])
        start = time.perf_counter()
        lexical = rank_candidates(notices, prefs)
        rankings = {"keyword": [r.notice.notice_id for r in lexical]}
        positive = {"keyword": [r.notice.notice_id for r in lexical if r.include_matches]}
        elapsed = {"keyword": round((time.perf_counter() - start) * 1000, 4)}
        for mode, index in indexes.items():
            name = "bm25_" + mode
            start = time.perf_counter()
            ranked = index.rank(prefs)
            rankings[name] = [r.notice.notice_id for r in ranked]
            positive[name] = [r.notice.notice_id for r in ranked if r.score > 0]
            elapsed[name] = round((time.perf_counter() - start) * 1000, 4)
        if extended:
            for mode, index in indexes.items():
                name = 'bm25_dictionary_' + mode
                start = time.perf_counter()
                ranked = index.rank(prefs, expansions=dictionary_expand(prefs))
                rankings[name] = [r.notice.notice_id for r in ranked]
                positive[name] = [r.notice.notice_id for r in ranked if r.score > 0]
                elapsed[name] = round((time.perf_counter() - start) * 1000, 4)
            for mode, index in tfidf_indexes.items():
                name = 'tfidf_' + mode
                start = time.perf_counter()
                ranked = index.rank(prefs)
                rankings[name] = [r.notice.notice_id for r in ranked]
                positive[name] = [r.notice.notice_id for r in ranked if r.score > 0]
                elapsed[name] = round((time.perf_counter() - start) * 1000, 4)
        if claude_plans is not None:
            for mode, index in indexes.items():
                name = 'bm25_claude_' + mode
                start = time.perf_counter()
                ranked = index.rank(prefs, expansions=claude_plans[case['case_id']])
                rankings[name] = [r.notice.notice_id for r in ranked]
                positive[name] = [r.notice.notice_id for r in ranked if r.score > 0]
                elapsed[name] = round((time.perf_counter() - start) * 1000, 4)
        scores = {}
        ids = {n.notice_id for n in notices}
        for method, ranked in rankings.items():
            if len(ranked) != len(ids) or set(ranked) != ids:
                raise ValueError("retrieval_candidate_coverage")
            for k in KS:
                scores[f"{method}_top{k}"] = metrics(ranked[:k], gold)
            scores[f"{method}_positive_only"] = metrics(positive[method], gold)
        scores["all_candidates"] = metrics(rankings["keyword"], gold)
        rows.append({"case_id": case["case_id"], "gold": sorted(gold),
                     "rankings": rankings, "query_ms": elapsed, "metrics": scores})
    if not rows:
        raise ValueError("empty_retrieval_evaluation")
    summary = {}
    for mode in rows[0]["metrics"]:
        values = [r["metrics"][mode] for r in rows]
        hits = sum(v["hits"] for v in values)
        expected = sum(v["expected"] for v in values)
        selected = sum(v["selected"] for v in values)
        ndcgs = [v["ndcg"] for v in values if v["ndcg"] is not None]
        negatives = [v for v in values if v["expected"] == 0]
        summary[mode] = {"hits": hits, "expected": expected, "selected": selected,
                         "recall": hits / expected if expected else None,
                         "precision": hits / selected if selected else None,
                         "macro_ndcg": sum(ndcgs) / len(ndcgs) if ndcgs else None,
                         "no_match_cases": len(negatives),
                         "no_match_correct_empty": sum(v["selected"] == 0 for v in negatives),
                         "no_match_selected": sum(v["selected"] for v in negatives)}
    latency = {}
    for mode in rows[0]["query_ms"]:
        values = sorted(r["query_ms"][mode] for r in rows)
        latency[mode] = {"p50_ms": values[math.ceil(len(values)*0.5)-1],
                         "p95_ms": values[math.ceil(len(values)*0.95)-1]}
    return {"corpus_size": len(notices), "cases": len(rows), "index_build_ms": build_ms,
            "query_latency": latency, "summary": summary, "rows": rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", args.out):
        parser.error("invalid_output_name")
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / (args.out + ".json")
    if path.exists():
        parser.error("output_already_exists")
    digest, corpus_digest, notices, cases = load_cases()
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                         stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    report = {"dataset_sha256": digest, "corpus_sha256": corpus_digest,
              "code_commit": commit, "gold_status": "draft",
              "quality_status": "pending_human_relevance_review",
              "bm25_config": {"k1": 1.2, "b": 0.75, "aggregation": "max_per_condition",
                              "tokenizers": ["word", "char_bigram"]},
              "original": compare(notices, cases),
              "reversed": compare(list(reversed(notices)), cases)}
    with path.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"out": str(path), "original": report["original"]["summary"],
                      "reversed": report["reversed"]["summary"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
