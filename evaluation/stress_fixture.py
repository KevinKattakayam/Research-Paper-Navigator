"""Replay directional retrieval on an authored, model-free fixture."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from navigator.pdf import parse_pdf
from navigator.store import Corpus, fingerprint
from navigator.stress import StressRequest, run


def main():
    cases = [
        ("support-1", "Optical assay growth increased under the paired assay.", "support"),
        ("support-2", "Optical assay growth increased under voltage calibration.", "support"),
        ("support-3", "Optical assay growth increased with standard calibration.", "support"),
        ("support-4", "Optical assay growth increased in an extended protocol.", "support"),
        ("support-5", "Optical assay growth increased in the optical assay.", "support"),
        ("counter", "Optical assay growth decreased in a controlled trial.", "conflict"),
        ("alternative", "Optical assay growth was attributed to confounding.", "alternative"),
        ("qualification", "Optical assay growth was only seen in a subgroup.", "qualification"),
    ]
    with TemporaryDirectory(prefix="rpn-stress-fixture-") as root:
        corpus = Corpus(Path(root) / "fixture.sqlite3")
        corpus.initialize()
        ids = []
        for name, text, _ in cases:
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((72, 72), text)
                original = pdf.tobytes(no_new_id=True)
            paper = fingerprint(original)
            ids.append(paper)
            corpus.save(paper, name + ".pdf", original, parse_pdf(original))
        result = run(corpus, StressRequest(paper_ids=ids, conclusion="The optical assay growth increased."))
        lanes = {label: [item["filename"].removesuffix(".pdf") for item in entries]
                 for label, entries in result["panels"].items()}
        gold = {name for name, _, label in cases if label == "conflict"}
        scores = {label: {"relevant_retrieved": len(gold.intersection(names)), "relevant_total": len(gold),
                          "recall": len(gold.intersection(names)) / len(gold), "candidates": len(names)}
                  for label, names in {"support_only": lanes["support"], "conflict_lane": lanes["conflict"]}.items()}
        print(json.dumps({"source": "authored PDF fixtures", "papers": len(cases), "counterevidence": sorted(gold),
                          "lanes": lanes, "counterevidence_recall": scores, "live_calls": 0}, indent=2))


if __name__ == "__main__":
    main()
