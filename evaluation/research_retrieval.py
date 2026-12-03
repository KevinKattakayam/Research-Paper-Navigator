"""Passage-level retrieval evaluation. The CLI never calls external AI."""

import argparse
import hashlib
import json
import math
import resource
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from pydantic import BaseModel, ConfigDict, Field

from evaluation.hybrid_fixture import transport
from evaluation.run import CASES, FIXTURES, fixture_pdf
from navigator.orchestration import RetrievalOptions, orchestrate
from navigator.pdf import parse_pdf
from navigator.providers import EmbeddingSettings, OpenAIEmbeddings
from navigator.research_provider import ResearchProvider, ResearchSettings
from navigator.retrieval import RetrievalEngine
from navigator.store import Corpus, fingerprint

PROFILES = {
    "A_BM25": ("baseline", RetrievalOptions()),
    "B_semantic": ("dense", RetrievalOptions()),
    "C_RRF": ("hybrid", RetrievalOptions()),
    "D_section_context": ("hybrid", RetrievalOptions(parent=True, neighbors=1, section_priority=True)),
    "E_API_rerank": ("hybrid", RetrievalOptions(rerank=True)),
    "F_adaptive": ("lexical", RetrievalOptions(adaptive=True, parent=True, neighbors=1, balanced=True,
                                               section_priority=True, caption_priority=True, deduplicate=True)),
}


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    question: str = Field(min_length=1, max_length=500)
    paper_ids: list[str] = Field(min_length=1, max_length=100)
    relevant_ids: set[str]


class CorpusProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset: str = Field(min_length=1, max_length=160)
    version: str = Field(min_length=1, max_length=160)
    license: str = Field(min_length=1, max_length=160)
    terms_url: str = Field(pattern=r"^https://[^\s]+$", max_length=400)
    held_out_split: str = Field(min_length=1, max_length=160)
    adjudication: str = Field(min_length=1, max_length=1000)
    judgments_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def read_judgments(path, provenance_path=None):
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("Judgment manifest exceeds two MiB.")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    provenance = None
    if provenance_path:
        if provenance_path.stat().st_size > 16 * 1024:
            raise ValueError("Corpus provenance exceeds 16 KiB.")
        provenance = CorpusProvenance.model_validate_json(provenance_path.read_bytes())
        if provenance.judgments_sha256 != digest:
            raise ValueError("Judgment manifest changed after provenance was recorded.")
    judgments = [Judgment.model_validate_json(line) for line in raw.splitlines() if line.strip()]
    if len(judgments) > 2000:
        raise ValueError("The offline runner supports up to 2,000 judgments per run.")
    return judgments, digest, provenance


def _accounting(corpus):
    with corpus.connect() as db:
        row = db.execute("""SELECT count(*), coalesce(sum(reserved_microusd), 0),
                            coalesce(sum(charged_microusd), 0), coalesce(sum(input_tokens), 0)
                          FROM provider_usage""").fetchone()
    return dict(zip(("requests", "estimated_upper_microusd", "reported_usage_cost_microusd", "input_tokens"), row))


def evaluate(corpus, judgments, backend=None, assistant=None):
    if not judgments or len({case.name for case in judgments}) != len(judgments):
        raise ValueError("Provide a non-empty manifest with unique judgment names.")
    for case in judgments:
        if any(corpus.get_paper(paper) is None for paper in case.paper_ids):
            raise ValueError(f"Unknown corpus paper for judgment {case.name}")
        for identity in case.relevant_ids:
            source = corpus.get_passage(identity)
            if not source or source["paper_id"] not in case.paper_ids:
                raise ValueError(f"Gold passage missing or out of scope for judgment {case.name}")
    results = {}
    for name, (mode, options) in PROFILES.items():
        if (mode in {"hybrid", "dense"} and backend is None) or (options.rerank and assistant is None):
            results[name] = {"status": "unavailable"}
            continue
        if backend:
            backend.query_cache.clear()  # No warm cache benefit from an earlier profile.
        cases = []
        for judgment in judgments:
            before = _accounting(corpus)
            start = perf_counter_ns()
            result = orchestrate(corpus, backend, question=judgment.question, paper_ids=judgment.paper_ids,
                                 section=None, limit=10, mode=mode, allow_external=backend is not None,
                                 options=options, assistant=assistant)
            latency = (perf_counter_ns() - start) / 1e6
            after = _accounting(corpus)
            matches = result["matches"]
            divisions = [index for index, item in enumerate(matches, 1) if item["id"] in judgment.relevant_ids]
            gold_total = len(judgment.relevant_ids)
            ideal = sum(1 / math.log2(i + 2) for i in range(min(gold_total, 10)))
            # Expansion is recorded separately so supporting context cannot inflate top-k ranking.
            evidence = matches + result["context"]
            resolved = sum(
                all(item[name] == corpus_item[name] for name in ("id", "quote", "paper_id", "page", "bbox", "extraction"))
                for item in evidence if (corpus_item := corpus.get_passage(item["id"]))
            )
            cases.append({"name": judgment.name, "ranked": [item["id"] for item in matches],
                          "effective_mode": result["effective_mode"], "reason": result["reason"],
                          "context": [item["id"] for item in result["context"]],
                          "gold": sorted(judgment.relevant_ids),
                          "recall_at_5": sum(rank <= 5 for rank in divisions) / gold_total if gold_total else None,
                          "recall_at_10": len(divisions) / gold_total if gold_total else None,
                          "mrr": (1 / divisions[0] if divisions else 0) if gold_total else None,
                          "ndcg_at_10": sum(1 / math.log2(rank + 1) for rank in divisions) / ideal if ideal else None,
                          "precision": len(divisions) / len(matches) if matches else 0.0,
                          "evidence_returned": len(evidence), "evidence_resolved": resolved,
                          "latency_ms": round(latency, 3),
                          "usage": {key: after[key] - before[key] for key in before}})
        positives = [case for case in cases if case["gold"]]
        negatives = [case for case in cases if not case["gold"]]
        keys = ("recall_at_5", "recall_at_10", "mrr", "ndcg_at_10", "precision")
        results[name] = {
            "status": "measured",
            **{key: round(statistics.mean(case[key] for case in positives), 4) if positives else None for key in keys},
            "negative_no_results": sum(not case["ranked"] for case in negatives),
            "negative_cases": len(negatives), "latency_median_ms": statistics.median(case["latency_ms"] for case in cases),
            "resolved_citations": sum(case["evidence_resolved"] for case in cases),
            "returned_citations": sum(case["evidence_returned"] for case in cases),
            "usage": {key: sum(case["usage"][key] for case in cases) for key in _accounting(corpus)},
            "cases": cases,
        }
    return {"queries": len(judgments), "peak_process_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "results": results}


def _rerank_fixture(_key, payload):
    items = json.loads(payload["input"])["passages"]
    order = [item["index"] for item in reversed(items)]
    return {"status": "completed", "model": "reverse-fixture", "usage": {"input_tokens": 100, "output_tokens": 10},
            "output": [{"type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": json.dumps({"order": order})}]}]}


def fixture(root):
    corpus = Corpus(Path(root) / "fixture.sqlite3")
    corpus.initialize()
    identities = {}
    for name, quote in FIXTURES.items():
        pdf = fixture_pdf(quote)
        identity = identities[name] = fingerprint(pdf)
        corpus.save(identity, name, pdf, parse_pdf(pdf))
    settings = EmbeddingSettings("prescribed-fixture", "1", "fixture-only", 1, 100, 50, 100)
    backend = RetrievalEngine(corpus, OpenAIEmbeddings(settings, corpus, transport))
    backend.index(list(identities.values()))
    assistant = ResearchProvider(corpus, ResearchSettings("reverse-fixture", "fixture-only", 1, 1, 100, 50, 100),
                                 _rerank_fixture)
    judgments = [
        Judgment(name=f"fixture-{number}", question=query,
                 paper_ids=[identities[item] for item in sorted(scope or identities)],
                 relevant_ids={f"{identities[item]}.1.1" for item in relevant})
        for number, (query, scope, relevant) in enumerate(CASES, 1)
    ]
    return evaluate(corpus, judgments, backend, assistant) | {"evaluation": "synthetic with prescribed API responses"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--provenance", type=Path, help="Optional frozen corpus metadata and manifest checksum.")
    args = parser.parse_args()
    if bool(args.corpus) != bool(args.manifest):
        parser.error("Supply both --corpus and --manifest, or neither for the synthetic fixture.")
    if args.provenance and not args.corpus:
        parser.error("Provide a corpus and judgments with corpus provenance.")
    if args.corpus:
        if not args.corpus.is_file():
            parser.error("The corpus database does not exist.")
        try:
            judgments, digest, provenance = read_judgments(args.manifest, args.provenance)
            result = evaluate(Corpus(args.corpus), judgments)
        except (ValueError, OSError):
            parser.error("Check judgment scope, manifest limits, schema and provenance checksum.")
        result.update(evaluation="local annotated corpus, lexical only", judgments_sha256=digest,
                      provenance=provenance.model_dump() if provenance else None)
    else:
        with TemporaryDirectory() as directory:
            result = fixture(directory)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
