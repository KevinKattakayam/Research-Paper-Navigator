"""Opt-in live provider contract checks on generated text and public metadata."""

import argparse
import json
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.run import fixture_pdf
from navigator.answers import answer_question
from navigator.claims import extract_claims, get_graph
from navigator.discovery import ARXIV_ID, SearchFilters, normalize_doi
from navigator.discovery_http import DiscoveryError, DiscoveryHTTP
from navigator.discovery_service import DiscoveryService
from navigator.jobs import IngestionQueue
from navigator.pdf import parse_pdf
from navigator.providers import (
    EmbeddingSettings, OpenAIEmbeddings, ProviderBudgetExceeded, ProviderFailure, WorkflowBudget, openai_transport,
)
from navigator.research_provider import ResearchProvider, ResearchSettings, responses_transport
from navigator.store import Corpus, fingerprint

QUESTION = "How many quartz samples were measured in the calibration benchmark?"
SOURCE = "The quartz calibration benchmark measured 32 quartz samples."
MAX_MICROUSD = 50_000
MAX_TOKENS = 40_000
MAX_CALLS = 8


@dataclass
class Boundary:
    calls: int
    tokens: int
    output: int
    spending: int
    attempted: int = 0
    accounted_tokens: int = 0
    accounted_output: int = 0
    accounted_microusd: int = 0

    def reserve(self, payload, input_rate, output_rate=0):
        output = payload.get("max_output_tokens", 0)
        # Match the application's conservative serialized-byte allowance. Rates must be supplied by the operator.
        bound = len(json.dumps(payload).encode()) + 128
        cost = (bound * input_rate + output * output_rate + 999_999) // 1_000_000
        if (self.attempted >= self.calls or self.accounted_tokens + bound + output > self.tokens
                or self.accounted_output + output > self.output or self.accounted_microusd + cost > self.spending):
            raise ProviderBudgetExceeded("Live contract request exceeded its documented budget.")
        self.attempted += 1
        self.accounted_tokens += bound + output
        self.accounted_output += output
        self.accounted_microusd += cost


def _integrity(corpus, scope, reference):
    stored = corpus.get_passage(reference["passage_id"])
    return bool(stored and stored["paper_id"] == scope == reference["paper_id"]
                and stored["page"] == reference["page"] and reference["quotation"] in stored["quote"])


def inference(corpus, boundary, embedding, research, *, embed_send=openai_transport, research_send=responses_transport):
    source = fixture_pdf(SOURCE)
    identity = fingerprint(source)
    corpus.save(identity, "generated-contract-fixture.pdf", source, parse_pdf(source))
    passages = corpus.search("quartz calibration", [identity], None, 2)
    if not passages:
        raise RuntimeError("Generated PDF fixture has no evidence.")
    results = {}
    usage = []

    def check(name, action):
        try:
            results[name] = "passed" if action() else "response_did_not_satisfy_contract"
        except ProviderBudgetExceeded:
            results[name] = "budget_exhausted"
        except ProviderFailure:
            results[name] = "provider_unavailable_or_invalid"

    def embedding_transport(key, payload):
        boundary.reserve(payload, embedding.price_microusd_per_million)
        response = embed_send(key, payload)
        stamp_usage("embeddings", response, "total_tokens")
        return response

    def research_transport(key, payload):
        boundary.reserve(payload, research.input_rate, research.output_rate)
        response = research_send(key, payload)
        stamp_usage(payload["text"]["format"]["name"], response, "input_tokens")
        return response

    def stamp_usage(task, response, input_key):
        counts = response.get("usage") if isinstance(response, dict) else None
        if isinstance(counts, dict):
            safe = {key: counts[key] for key in (input_key, "output_tokens")
                    if type(counts.get(key)) is int and 0 <= counts[key] <= MAX_TOKENS}
            if safe:
                usage.append({"task": task, **safe})

    embed = OpenAIEmbeddings(embedding, corpus, embedding_transport)
    check("embeddings", lambda: len(embed.embed([SOURCE], WorkflowBudget(boundary.spending, 2))) == 1)
    if research is None:
        return inference_report(corpus, boundary, results, usage)
    provider = ResearchProvider(corpus, research, research_transport)
    answer = answer_question(corpus, provider, QUESTION, [identity], True)
    claims = answer["claims"]
    citations = [item for claim in claims for item in claim["supporting"] + claim["contradictory"]]
    results["answer"] = ("passed" if answer["provenance"]["generation_model"] and citations
                         and all(_integrity(corpus, identity, item) for item in citations)
                         else answer["abstention_reason"] or "response_did_not_satisfy_contract")
    results["semantic_support"] = ("passed" if answer["provenance"]["verification_model"] and citations
                                    else "not_exercised_or_invalid")

    def claims_contract():
        extract_claims(corpus, provider, identity, [row["id"] for row in passages])
        with corpus.connect() as db:
            evidence = db.execute("""SELECT p.id AS passage_id,p.paper_id,p.page,e.quotation
                                     FROM claim_evidence e JOIN passages p ON p.id=e.passage_id""").fetchall()
        return bool(get_graph(corpus, [identity], None, 5, 0)["claims"] and evidence
                    and all(_integrity(corpus, identity, item) for item in evidence))

    check("scientific_claims", claims_contract)
    check("query_refinement", lambda: bool(provider.decompose(QUESTION, provider.budget())))
    check("reranking", lambda: sorted(provider.rerank(QUESTION, passages, provider.budget())) == list(range(len(passages))))
    return inference_report(corpus, boundary, results, usage)


def inference_report(corpus, boundary, results, usage):
    with corpus.connect() as db:
        billed = [dict(row) for row in db.execute(
            "SELECT provider,input_tokens,reserved_microusd,charged_microusd FROM provider_usage ORDER BY id"
        )]
    return {"kind": "live_inference_contract", "checks": results, "attempts": boundary.attempted,
            "reserved_input_and_output_tokens_upper_estimate": boundary.accounted_tokens,
            "requested_output_tokens_limit_total": boundary.accounted_output,
            "conservative_reserved_microusd": boundary.accounted_microusd, "ledger": billed, "reported_usage": usage}


class MetadataTransport(DiscoveryHTTP):
    def __init__(self, limit, contact=""):
        super().__init__(contact)
        self.limit = limit
        self.observed_attempts = 0

    def _get(self, host, path, limit, media):
        if self.observed_attempts >= self.limit:
            raise DiscoveryError("validation_request_limit")
        self.observed_attempts += 1
        return super()._get(host, path, limit, media)


def metadata(corpus, provider, doi, limit, permitted_pdf=None):
    transport = MetadataTransport(limit, os.getenv("RPN_DISCOVERY_CONTACT", "").strip())
    service = DiscoveryService(corpus, IngestionQueue(corpus), contact=transport.contact, fetch=transport)
    checks = {}
    for page in (1, 2):
        result = service.search(SearchFilters(query="machine learning", providers=[provider], page=page))
        response = result["providers"][0]
        checks[f"search_page_{page}"] = response["status"] if result["records"] else (
            response["status"] if response["status"] != "ok" else "no_records_returned")
    try:
        resolved = service.resolve(doi)
        checks["doi"] = "passed" if any(item["primary"]["doi"] == doi for item in resolved["records"]) else "not_resolved"
        if permitted_pdf:
            job = service.queue_preprint(permitted_pdf)
            checks["authorized_pdf"] = "passed" if job["id"] and job["status"] == "queued" else "not_queued"
    except DiscoveryError as exc:
        checks["doi_or_pdf"] = exc.code
    return {"kind": "live_metadata_contract", "provider": provider, "checks": checks, "attempts": transport.observed_attempts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("inference", "crossref", "arxiv"))
    parser.add_argument("--allow-live", action="store_true", help="Confirm explicitly authorized network requests.")
    parser.add_argument("--profile", choices=("embeddings-smoke", "full-contract"))
    parser.add_argument("--requests", type=int, required=True)
    parser.add_argument("--tokens", type=int)
    parser.add_argument("--output-tokens", type=int)
    parser.add_argument("--microusd", type=int)
    parser.add_argument("--doi")
    parser.add_argument("--authorized-arxiv-pdf", metavar="VERSIONED_ID")
    args = parser.parse_args()
    if not args.allow_live or not 1 <= args.requests <= MAX_CALLS:
        parser.error("Explicit live authorization and a request limit of 1 to 8 are required.")
    if args.profile and args.scope != "inference":
        parser.error("Select inference to use a profile.")
    if args.scope == "inference":
        smoke = args.profile == "embeddings-smoke"
        if smoke and (args.requests != 1 or args.output_tokens not in (None, 0)):
            parser.error("Embeddings smoke requires one request and zero output tokens.")
        budget = (args.tokens, 0 if smoke else args.output_tokens, args.microusd)
        if not args.tokens or args.tokens < 1 or not args.microusd or args.microusd < 1 or (
                not smoke and (not args.output_tokens or args.output_tokens < 1)):
            parser.error("Set explicit total token, output token and spending limits.")
        if budget[1] > args.tokens or args.tokens > MAX_TOKENS or args.microusd > MAX_MICROUSD:
            parser.error("Budget exceeds the supported validation limits.")
        try:
            embed = EmbeddingSettings.from_environment()
            research = None if smoke else ResearchSettings.from_environment()
        except ValueError:
            parser.error("Configure valid embedding and research profiles in the backend environment.")
        if not embed:
            parser.error("Configure an embedding model, credential and budget before running.")
        if not smoke and (not research or not research.verifier_model):
            parser.error("Configure embedding, research and separate verifier models before running.")
    else:
        doi = normalize_doi(args.doi or "")
        if not doi or doi.startswith("10.48550/arxiv.") != (args.scope == "arxiv"):
            parser.error("Provide a DOI for the selected metadata provider.")
        if args.authorized_arxiv_pdf:
            identity = args.authorized_arxiv_pdf
            if (args.scope != "arxiv" or not ARXIV_ID.fullmatch(identity) or "v" not in identity
                    or doi != "10.48550/arxiv." + identity.split("v")[0]):
                parser.error("A permitted PDF requires a versioned arXiv identifier matching the metadata DOI.")
    with TemporaryDirectory(prefix="rpn-live-contract-") as directory:
        corpus = Corpus(Path(directory) / "validation.sqlite3")
        corpus.initialize()
        try:
            report = (inference(corpus, Boundary(args.requests, *budget), embed, research) if args.scope == "inference"
                      else metadata(corpus, args.scope, doi, args.requests, args.authorized_arxiv_pdf))
        except (RuntimeError, ValueError, sqlite3.Error):
            parser.exit(1, "The provider contract check aborted. No raw response was printed.\n")
    print(json.dumps(report, indent=2))
    return int(any(value not in {"passed", "ok"} for value in report["checks"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
