"""Offline comparison smoke evaluation on authored or reviewed JSON Lines pairs."""

import argparse
import json
from pathlib import Path
from time import perf_counter_ns

from navigator.answers import reported_numbers
from navigator.comparisons import compatibility, normalize

CONTEXT = {
    "research_question": "effect on colony growth", "dataset": "GrowthBench",
    "dataset_version": "release 2", "population": "control-enrolled cultures",
    "method": "paired plate assay", "protocol": "same-hour measurement", "metric": "growth response",
    "metric_definition": "colony area change relative to pretreatment", "unit": "percent",
}


def claim(statement, fields, side):
    passage = f"fixture-{side}"
    return {
        "statement": statement,
        "evidence": [{"passage_id": passage, "role": "supporting_candidate", "extraction": "native", "page": 1,
                      "quotation": statement + " " + "; ".join(fields.values())}],
        "context": [{"kind": key, "passage_id": passage, "exact_value": value} for key, value in fields.items()],
    }


def fixture():
    examples = [
        ("agreement", "Growth increased.", "Growth increased.", {}, {}, "supports"),
        ("different_dataset", "Growth increased 15%.", "Growth increased 25%.",
         {"numerical_result": "15%"}, {"numerical_result": "25%", "dataset": "ReplicaBench"}, "not_comparable"),
        ("different_metric", "Growth increased 20%.", "Growth increased 30%.",
         {"numerical_result": "20%"}, {"numerical_result": "30%", "metric_definition": "colony count change"},
         "not_comparable"),
        ("same_context_values", "Growth increased 10%.", "Growth increased 15%.",
         {"numerical_result": "10%"}, {"numerical_result": "15%"}, "numerical_disagreement"),
        ("different_assay", "Growth increased.", "Growth decreased.", {},
         {"protocol": "overnight measurement"}, "methodological_difference"),
        ("different_settings", "Growth increased.", "Growth decreased.", {"setting": "20 degrees"},
         {"setting": "35 degrees"}, "context_dependent_difference"),
        ("insufficient_context", "Growth increased 10%.", "Growth increased 12%.", {"numerical_result": "10%"},
         {"numerical_result": "12%", "method": ""}, "insufficient_evidence"),
        ("opposite_directions", "Growth increased after treatment.", "Growth decreased after treatment.", {}, {},
         "direct_contradiction"),
    ]
    return [{"name": name, "left": claim(a, CONTEXT | la, "a"), "right": claim(b, CONTEXT | rb, "b"), "gold": gold}
            for name, a, b, la, rb, gold in examples]


def baseline(left, right):
    if normalize(left["statement"]) == normalize(right["statement"]):
        return "supports"
    a = {(value, percent) for _, value, percent in reported_numbers(left["statement"])}
    b = {(value, percent) for _, value, percent in reported_numbers(right["statement"])}
    return "direct_contradiction" if a and b and a != b else "insufficient_evidence"


def summarize(cases, method):
    labels = sorted({case["gold"] for case in cases} | {case[method] for case in cases})
    confusions = {gold: {predicted: 0 for predicted in labels} for gold in labels}
    for case in cases:
        confusions[case["gold"]][case[method]] += 1
    f1 = []
    for label in labels:
        matches = confusions[label][label]
        actual = sum(confusions[label].values())
        predicted = sum(confusions[other][label] for other in labels)
        f1.append(2 * matches / (actual + predicted) if actual + predicted else 0)
    return {"macro_f1": round(sum(f1) / len(f1), 4), "confusion": confusions,
            "correct": sum(case[method] == case["gold"] for case in cases)}


def evaluate(examples):
    results = []
    for item in examples:
        left, right = item["left"], item["right"]
        start = perf_counter_ns()
        answer = compatibility(left, right)
        results.append({"name": item["name"], "gold": item["gold"],
                        "context_free": baseline(left, right), "context_gate": answer["relationship"],
                        "compatibility": answer["compatibility_state"], "numeric": answer["numeric"]["status"],
                        "wall_ms": round((perf_counter_ns() - start) / 1e6, 3)})
    if not results:
        raise ValueError("Provide at least one comparison annotation.")
    return {"total": len(results), "methods": {method: summarize(results, method)
                                               for method in ("context_free", "context_gate")}, "cases": results}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, help="Reviewed JSONL rows with name, left, right, and gold")
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()] if args.manifest else fixture()
    report = evaluate(rows) | {"source": "supplied annotations" if args.manifest else "authored synthetic checks only",
                               "live_model_calls": 0}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
