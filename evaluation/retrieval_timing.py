"""Measure retrieval on the checksummed, privately held publisher PDF set."""

import argparse
import json
import math
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from evaluation.public_pdfs import CASES, SOURCES, measure
from evaluation.research_retrieval import PROFILES
from navigator.orchestration import orchestrate
from navigator.store import Corpus


def timed_profiles(folder, database):
    measure(folder, database)
    corpus = Corpus(database)
    queries = [item[1] for item in CASES] + ["quark gluon plasma", "What was the clinical hazard ratio?"]
    results = {}
    for label in ("A_BM25", "F_adaptive"):
        mode, options = PROFILES[label]
        timings = []
        signatures = []
        for _ in range(16):
            for question in queries:
                start = perf_counter_ns()
                result = orchestrate(corpus, None, question=question, paper_ids=list(SOURCES.values()),
                                     section=None, options=options, mode=mode)
                timings.append((perf_counter_ns() - start) / 1e6)
                if len(signatures) < len(queries):
                    signatures.append([[item["id"] for item in result[key]] for key in ("matches", "context")])
        cold, warm = timings[:len(queries)], timings[len(queries):]
        results[label] = {
            "first_median_ms": statistics.median(cold),
            "first_p95_ms": sorted(cold)[math.ceil(0.95 * len(cold)) - 1],
            "warm_median_ms": statistics.median(warm),
            "warm_p95_ms": sorted(warm)[math.ceil(0.95 * len(warm)) - 1],
            "first_samples": len(cold), "warm_samples": len(warm), "signatures": signatures,
        }
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="rpn-retrieval-timing-") as directory:
        print(json.dumps(timed_profiles(args.folder, Path(directory) / "corpus.sqlite3"), indent=2))


if __name__ == "__main__":
    main()
