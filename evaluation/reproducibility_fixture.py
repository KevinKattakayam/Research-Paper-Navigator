"""Replay authored reporting cases on generated PDFs or an explicitly supplied manifest."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from navigator.pdf import parse_pdf
from navigator.reproducibility import assess, default_rubric
from navigator.store import Corpus, fingerprint


FIXTURE = [
    {"name": "exact_seed", "text": "Random seed was 42 for all three runs.", "dimension": "seed", "expected": "partially_reported"},
    {"name": "unmentioned_seed", "text": "We split the data by collection dates.", "dimension": "seed", "expected": "not_found"},
    {"name": "disclosed_access", "text": "Dataset is available by application to the project curator.", "dimension": "dataset_access", "expected": "partially_reported"},
    {"name": "dataset_license_missing", "text": "Dataset is available by application to the project curator.", "dimension": "dataset_license", "expected": "not_found"},
    {"name": "discussion_near_match", "text": "Earlier studies discuss learning rate selection.", "dimension": "hyperparameters", "expected": "not_found"},
    {"name": "paraphrased_seed_missed", "text": "We used 41 to initialize the pseudorandom generator in every run.", "dimension": "seed", "expected": "partially_reported"},
    {"name": "empty_source", "text": "", "dimension": "seed", "expected": "unverifiable"},
]


def run(cases):
    results = []
    with TemporaryDirectory(prefix="rpn-reporting-") as directory:
        corpus = Corpus(Path(directory) / "reporting.sqlite3")
        corpus.initialize()
        for case in cases:
            with pymupdf.open() as document:
                page = document.new_page()
                if case["text"]:
                    page.insert_textbox((50, 50, 550, 750), case["text"])
                pdf = document.tobytes(no_new_id=True)
            paper_id = fingerprint(pdf)
            corpus.save(paper_id, case["name"] + ".pdf", pdf, parse_pdf(pdf))
            rubric = default_rubric()
            rubric.dimensions = [item for item in rubric.dimensions if item.key == case["dimension"]]
            report, = assess(corpus, [paper_id], rubric)
            item, = report["items"]
            source = item["evidence"]
            citation_valid = None
            if source:
                passage = corpus.get_passage(source["passage_id"])
                citation_valid = (source["quote"] in passage["quote"] and source["page"] == passage["page"]
                                  and source["paper_id"] == passage["paper_id"])
            results.append({"name": case["name"], "dimension": case["dimension"], "expected": case["expected"],
                            "actual": item["state"], "citation_valid": citation_valid})
    return {
        "cases": results,
        "exact_matches": sum(item["actual"] == item["expected"] for item in results),
        "citations_resolved": sum(item["citation_valid"] is True for item in results),
        "citations_total": sum(item["citation_valid"] is not None for item in results),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="JSON Lines with name, text, dimension and expected state")
    args = parser.parse_args()
    cases = [json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()] if args.manifest else FIXTURE
    print(json.dumps(run(cases) | {"source": "local supplied manifest" if args.manifest else "authored synthetic cases"}, indent=2))


if __name__ == "__main__":
    main()
