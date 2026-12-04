"""Offline replay of researcher-annotated gap workflow states."""

import argparse
import json
from pathlib import Path

from navigator.gaps import _revision


def fixture():
    searched = [{"id": 1, "status": "searched"}]
    approved = [{"decision": "approve_within_scope", "run_id": 1}]
    def candidate(verdict):
        return [{"run_id": 1, "latest_screening": {"verdict": verdict}}]
    return [
        {"name": "limitations_only", "gold": "insufficient_literature_coverage",
         "runs": [], "reviews": [], "candidates": []},
        {"name": "completed_unreviewed", "gold": "unresolved",
         "runs": searched, "reviews": [], "candidates": candidate("requires_full_text_review")},
        {"name": "reviewed_direct_counterexample", "gold": "contradicted_by_existing_evidence",
         "runs": searched, "reviews": [], "candidates": candidate("direct_counterexample")},
        {"name": "reviewed_partial_counterexample", "gold": "weakened_by_counterexamples",
         "runs": searched, "reviews": [], "candidates": candidate("partial_counterexample")},
        {"name": "scope_reviewed", "gold": "supported_within_searched_corpus",
         "runs": searched, "reviews": approved, "candidates": candidate("related_but_different")},
        {"name": "old_approval", "gold": "unresolved",
         "runs": [{"id": 2, "status": "searched"}] + searched, "reviews": approved,
         "candidates": candidate("not_relevant")},
        {"name": "human_scope_correction", "gold": "requires_narrower_scope",
         "runs": searched, "reviews": [{"decision": "narrow_scope", "run_id": 1}],
         "candidates": []},
    ]


def run(rows):
    results = []
    for row in rows:
        actual = _revision(row["runs"], row["reviews"], row["candidates"])
        # Candidate-only comparator makes no conclusion beyond the initial limited evidence.
        results.append({"name": row["name"], "gold": row["gold"],
                        "limitations_only": "insufficient_literature_coverage", "challenged": actual})
    return {
        "cases": results,
        "total": len(results),
        "exact_matches": {method: sum(row[method] == row["gold"] for row in results)
                          for method in ("limitations_only", "challenged")},
        "live_metadata_or_inference_calls": 0,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, help="JSON Lines with name, gold, runs, reviews and candidates")
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()] if args.manifest else fixture()
    print(json.dumps(run(rows) | {"source": "supplied audit states" if args.manifest else "authored synthetic audit states"}, indent=2))


if __name__ == "__main__":
    main()
