"""Score independently annotated, licensed result pairs; ships with no benchmark data."""

import argparse
import json
from pathlib import Path

FIELDS = ("dataset", "dataset_version", "evaluation_split", "metric", "metric_definition",
          "averaging_method", "numerical_result", "unit", "protocol", "sample_size",
          "method", "baseline", "uncertainty", "variability")
VERDICTS = {"Comparable", "Not directly comparable", "Insufficient evidence"}


def read_jsonl(path):
    rows = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    ids = [row["pair_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("Pair IDs must be unique.")
    return {row["pair_id"]: row for row in rows}


def evaluate(gold, predicted):
    if not gold or set(gold) != set(predicted):
        raise ValueError("Ground truth and predictions must contain the same nonempty pair IDs.")
    counts = {"pairs": len(gold), "fields": 0, "field_exact": 0, "missing_fields": 0,
              "missing_correct": 0, "citation_checks": 0, "citation_correct": 0,
              "verdict_correct": 0, "unsupported_winners": 0,
              "numerical_checks": 0, "numerical_correct": 0,
              "dataset_checks": 0, "dataset_correct": 0,
              "metric_checks": 0, "metric_correct": 0}
    failures = []
    for identity, expected in gold.items():
        actual = predicted[identity]
        if expected["verdict"] not in VERDICTS or actual["verdict"] not in VERDICTS:
            raise ValueError("Unknown comparability verdict.")
        counts["verdict_correct"] += expected["verdict"] == actual["verdict"]
        counts["unsupported_winners"] += actual.get("performance_winner") is not None and not expected.get("winner_supported", False)
        for side in (0, 1):
            for field, wanted in expected["profiles"][side]["fields"].items():
                if field not in FIELDS:
                    raise ValueError("Unknown assessed field.")
                got = actual["profiles"][side]["fields"].get(field, "Not reported")
                counts["fields"] += 1
                counts["field_exact"] += wanted == got
                if field in ("numerical_result", "dataset", "metric"):
                    name = {"numerical_result": "numerical", "dataset": "dataset", "metric": "metric"}[field]
                    counts[f"{name}_checks"] += 1
                    counts[f"{name}_correct"] += wanted == got
                if wanted == "Not reported":
                    counts["missing_fields"] += 1
                    counts["missing_correct"] += got == wanted
                if wanted != got:
                    failures.append({"pair_id": identity, "side": side, "field": field})
            profile_gold, profile_pred = expected["profiles"][side], actual["profiles"][side]
            if "citation" in profile_gold:
                wanted_citation = profile_gold["citation"]
                got_citation = profile_pred.get("citation_context") or {}
                correct = all(got_citation.get(key) == value for key, value in wanted_citation.items())
            elif "citation_id" in profile_gold:
                correct = profile_gold["citation_id"] == profile_pred.get("citation_id")
            else:
                correct = None
            if correct is not None:
                counts["citation_checks"] += 1
                counts["citation_correct"] += correct
                if not correct:
                    failures.append({"pair_id": identity, "side": side, "error": "citation"})
        if expected["verdict"] != actual["verdict"]:
            failures.append({"pair_id": identity, "error": "verdict"})
    return {"counts": counts, "failures": failures,
            "limitations": "Field strings and source locations are scored literally. Annotation approval does not prove application accuracy; scientific validity and reviewer agreement are separate."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ground_truth", help="Untracked, independently checked licensed JSONL")
    parser.add_argument("predictions", help="Untracked application predictions JSONL")
    arguments = parser.parse_args()
    print(json.dumps(evaluate(read_jsonl(arguments.ground_truth), read_jsonl(arguments.predictions)), indent=2))
