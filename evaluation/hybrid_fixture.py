"""A-D retrieval smoke comparison using prescribed vectors, without a model or a network."""

import json
import math
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from evaluation.run import CASES, FIXTURES, fixture_pdf
from navigator.pdf import parse_pdf
from navigator.providers import EmbeddingSettings, OpenAIEmbeddings
from navigator.retrieval import RetrievalEngine
from navigator.store import Corpus, fingerprint

# Prescribed vectors intentionally include off-target matches and a misleading query.
VECTORS = {
    FIXTURES["quartz"]: [1, 0, 0],
    FIXTURES["amber"]: [0.8, 0.6, 0],
    FIXTURES["cedar"]: [0, 0, 1],
    "quartz": [1, 0, 0],
    "benchmark": [1, 1, 0],
    "cedar experiment": [0.8, 0, 0.2],
    "benchmark quartz": [0.8, 0.6, 0],
    "oceanic": [0, 0, 1],
}


def transport(_key, payload):
    texts = payload["input"]
    return {"model": payload["model"], "usage": {"total_tokens": len(texts)},
            "data": [{"embedding": VECTORS[text], "index": index} for index, text in enumerate(texts)]}


def run(directory):
    corpus = Corpus(Path(directory) / "fixture.sqlite3")
    corpus.initialize()
    identities = {}
    for name, quote in FIXTURES.items():
        pdf = fixture_pdf(quote)
        identity = identities[name] = fingerprint(pdf)
        corpus.save(identity, name, pdf, parse_pdf(pdf))
    settings = EmbeddingSettings("prescribed-fixture", "1", "fixture-only", 1, 100, 50, 100)
    engine = RetrievalEngine(corpus, OpenAIEmbeddings(settings, corpus, transport))
    engine.index(list(identities.values()))
    results = {}
    for mode in ("baseline", "lexical", "dense", "hybrid"):
        cases = []
        for query, scope, relevant in CASES:
            ids = [identities[item] for item in sorted(scope)] if scope else None
            start = perf_counter_ns()
            if mode in {"baseline", "lexical"}:
                matches = corpus.search(query, ids, None, 10)
            else:
                matches = engine.search(query, ids, None, 10, mode)["matches"]
            elapsed = (perf_counter_ns() - start) / 1e6
            labels = [item["filename"] for item in matches]
            ranks = [rank for rank, name in enumerate(labels, 1) if name in relevant]
            ideal = sum(1 / math.log2(rank + 1) for rank in range(1, len(relevant) + 1))
            resolved = sum(
                bool((stored := corpus.get_passage(item["id"])) and stored["quote"] == item["quote"]
                     and stored["page"] == item["page"] and stored["paper_id"] == item["paper_id"])
                for item in matches
            )
            cases.append({
                "query": query, "scope": sorted(scope) if scope else None, "ranked": labels,
                "gold": sorted(relevant), "recall_at_5": sum(rank <= 5 for rank in ranks) / len(relevant) if relevant else None,
                "recall_at_10": len(ranks) / len(relevant) if relevant else None,
                "mrr": 1 / ranks[0] if ranks else 0,
                "ndcg_at_10": sum(1 / math.log2(rank + 1) for rank in ranks) / ideal if ideal else None,
                "citation_validity": {"resolved": resolved, "returned": len(matches)}, "ms": round(elapsed, 3),
            })
        positives = [row for row in cases if row["gold"]]
        negatives = [row for row in cases if not row["gold"]]
        results[mode] = {
            metric: round(statistics.mean(row[metric] for row in positives), 4)
            for metric in ("recall_at_5", "recall_at_10", "mrr", "ndcg_at_10")
        } | {"empty_negatives": sum(not row["ranked"] for row in negatives),
             "median_ms": round(statistics.median(row["ms"] for row in cases), 3), "cases": cases}
    return {"evaluation": "synthetic workflow comparison with prescribed mock vectors",
            "synthetic_papers": len(FIXTURES), "queries": len(CASES), "results": results}


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        print(json.dumps(run(directory), indent=2))
