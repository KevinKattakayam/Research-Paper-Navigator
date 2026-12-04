"""Reproducible synthetic smoke benchmark for the lexical baseline."""

import json
import math
import sqlite3
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import pymupdf

from navigator.pdf import PARSER_VERSION, parse_pdf
from navigator.store import Corpus, fingerprint

FIXTURES = {
    "quartz": "The quartz benchmark uses 32 samples.",
    "amber": "The amber benchmark uses 48 samples.",
    "cedar": "The cedar experiment reports an F1 score of 0.82.",
}
# Relevance labels are defined against complete source passages.
CASES = [
    ("quartz", None, {"quartz"}),
    ("benchmark", None, {"quartz", "amber"}),
    ("cedar experiment", None, {"cedar"}),
    ("benchmark quartz", None, {"quartz"}),
    ("benchmark", {"amber"}, {"amber"}),
    ("oceanic", None, set()),
    ("quartz", {"cedar"}, set()),
]
K = 3


def fixture_pdf(text):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((60, 60), text)
        return doc.tobytes(no_new_id=True)


def measure(corpus):
    sources = {}
    ingestions = []
    for label, quote in FIXTURES.items():
        data = fixture_pdf(quote)
        paper_id = fingerprint(data)
        sources[label] = paper_id
        start = perf_counter_ns()
        corpus.save(paper_id, label, data, parse_pdf(data))
        ingestions.append((perf_counter_ns() - start) / 1e6)

    cases = []
    citations = 0
    resolved = 0
    for query, scope, relevant in CASES:
        start = perf_counter_ns()
        matches = corpus.search(query, [sources[label] for label in sorted(scope)] if scope else None, None, K)
        elapsed = (perf_counter_ns() - start) / 1e6
        ranked_labels = [row["filename"] for row in matches]
        ranks = [rank for rank, label in enumerate(ranked_labels, 1) if label in relevant]
        for match in matches:
            citations += 1
            passage = corpus.get_passage(match["id"])
            if (passage and passage["page"] == 1 and passage["paper_id"] == sources[match["filename"]]
                    and passage["quote"] == FIXTURES[match["filename"]]):
                resolved += 1
        ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(K, len(relevant)) + 1))
        cases.append({
            "query": query,
            "scope": sorted(scope) if scope else None,
            "relevant": sorted(relevant),
            "ranked": ranked_labels,
            "precision_at_k": len(ranks) / K,
            "recall_at_k": len(ranks) / len(relevant) if relevant else None,
            "reciprocal_rank": 1 / ranks[0] if ranks else 0,
            "ndcg_at_k": sum(1 / math.log2(rank + 1) for rank in ranks) / ideal if ideal else None,
            "latency_ms": round(elapsed, 3),
        })

    positives = [case for case in cases if case["relevant"]]
    negatives = [case for case in cases if not case["relevant"]]
    fields = ("precision_at_k", "recall_at_k", "reciprocal_rank", "ndcg_at_k")
    return {
        "fixture": "three synthetic one-page papers",
        "retrieval": "SQLite FTS5 BM25",
        "sqlite": sqlite3.sqlite_version,
        "parser": PARSER_VERSION,
        "pymupdf": pymupdf.VersionBind,
        "k": K,
        "positive_query_macro_average": {
            field: round(statistics.mean(case[field] for case in positives), 4) for field in fields
        },
        "negative_queries_abstained": sum(not case["ranked"] for case in negatives),
        "negative_queries": len(negatives),
        "exact_resolved_citations": resolved,
        "returned_citations": citations,
        "median_ingestion_ms": round(statistics.median(ingestions), 3),
        "median_search_ms": round(statistics.median(case["latency_ms"] for case in cases), 3),
        "ingestion_ms": [round(value, 3) for value in ingestions],
        "cases": cases,
    }


def main():
    with TemporaryDirectory(prefix="rpn-evaluation-") as temp_dir:
        corpus = Corpus(Path(temp_dir) / "benchmark.sqlite3")
        corpus.initialize()
        report = measure(corpus)
    print(json.dumps(report, indent=2))
    if report["exact_resolved_citations"] != report["returned_citations"]:
        raise SystemExit("Citation integrity check failed.")


if __name__ == "__main__":
    main()
