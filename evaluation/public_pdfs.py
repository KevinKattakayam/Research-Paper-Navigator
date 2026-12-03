"""Offline, narrow real-document checkpoint with three pinned publisher PDFs."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from evaluation.research_retrieval import Judgment, evaluate
from navigator.pdf_process import extract_in_worker, render_in_worker
from navigator.store import Corpus, fingerprint

SOURCES = {
    "1003285": "35648a3880bdd8bf30e8212a3847b7bd35f504ee5ccbd1ad3856d206acd181db",
    "1005510": "ed60d4b71c36d650757c7adfe1d52afb5b6b125b7b747f74f79d5ad80e94c017",
    "1012179": "e887af39e1982b7e164100bf591409340fdbed78153fc11f8a04696518123122",
}
# Gold locations were checked against publisher PDFs. Match whitespace-normalized source text.
CASES = (
    ("randomness", "What should be recorded when analyses depend on random sampling?", "1003285", 2, "Underlying Random Seeds"),
    ("raw-plot-data", "How should the data behind a plot be retained?", "1003285", 3, "Always Store Raw Data behind Plots"),
    ("archive-versions", "How are external software dependencies recorded for replication?", "1003285", 2, "Archive the Exact Versions"),
    ("project-layout", "Where does the article show an example of how to organize project files?", "1005510", 11, "Box 3. Project layout"),
    ("metadata", "How can a software artifact be made easier for others to discover?", "1012179", 6, "Use rich metadata"),
    ("data-sharing", "Which factors guide whether to release a knowledge artifact?", "1012179", 4, "Factors that may influence"),
)


def measure(folder, database):
    corpus = Corpus(database)
    corpus.initialize()
    sources = {}
    records = {}
    for label, expected in SOURCES.items():
        source = (folder / f"{label}.pdf").read_bytes()
        if fingerprint(source) != expected:
            raise ValueError(f"Publisher PDF {label} did not match the verified revision.")
        sources[label] = source
        start = perf_counter()
        paper = extract_in_worker(source)
        corpus.save(expected, f"{label}.pdf", source, paper)
        records[label] = {"sha256": expected, "pages": paper.page_count, "textless_pages": paper.pages_without_text,
                          "passages": len(paper.passages), "grids": [grid.page for grid in paper.layout.grids],
                          "captions": sum(item.kind.endswith("_caption") for item in paper.passages),
                          "ingest_ms": round(1000 * (perf_counter() - start), 3)}
    judgments = []
    renders = []
    with corpus.connect() as db:
        for name, question, source, page, snippet in CASES:
            candidates = db.execute("SELECT id,quote FROM passages WHERE paper_id=? AND page=?",
                                    (SOURCES[source], page))
            gold = {item["id"] for item in candidates if snippet in " ".join(item["quote"].split())}
            if not gold:
                raise ValueError(f"Expected evidence for {name} was not extracted.")
            judgments.append(Judgment(name=name, question=question, paper_ids=list(SOURCES.values()), relevant_ids=gold))
            for locator in sorted(gold):
                _, _, bbox = corpus.source_for_passage(locator)
                start = perf_counter()
                png = render_in_worker(sources[source], page, bbox)
                renders.append({"name": name, "page": page, "bytes": len(png),
                                "render_ms": round(1000 * (perf_counter() - start), 3)})
                (folder / f"{name}-highlight.png").write_bytes(png)
    judgments.extend(Judgment(name=name, question=query, paper_ids=list(SOURCES.values()), relevant_ids=set())
                     for name, query in (("unrelated", "quark gluon plasma"), ("unsupported", "What was the clinical hazard ratio?")))
    result = evaluate(corpus, judgments)
    for configuration in result["results"].values():
        if configuration["status"] == "measured":
            positives = [case for case in configuration["cases"] if case["gold"]]
            configuration["recall_at_1"] = sum(bool(set(case["ranked"][:1]) & set(case["gold"])) / len(case["gold"])
                                              for case in positives) / len(positives)
    return {"scope": "three public publisher PDFs, manually anchored smoke benchmark", "papers": records,
            "render_checks": renders, "database_bytes": database.stat().st_size, **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Private folder containing publisher PDFs by article number.")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="rpn-public-pdf-") as directory:
        print(json.dumps(measure(args.folder, Path(directory) / "corpus.sqlite3"), indent=2))


if __name__ == "__main__":
    main()
