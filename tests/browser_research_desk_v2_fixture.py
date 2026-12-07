"""Local visual/interaction fixture for the React cloud research desk.

The API responses in this harness are synthetic and must never be cited as hosted
authentication, Gemini, document-processing, or scientific-quality acceptance.
"""

import argparse
import json
import mimetypes
import os
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = Path(os.environ.get("RPN_BROWSER_WEB", ROOT / "navigator" / "web" / "cloud_app"))
WORKSPACE = "00000000-0000-0000-0000-000000000009"
WORKSPACE_B = "00000000-0000-0000-0000-000000000019"
DOCS = [
    "00000000-0000-0000-0000-00000000000a",
    "00000000-0000-0000-0000-00000000000b",
]
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c63606060f80f00010401005fe5c34b0000000049454e44ae426082"
)


class StaticHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/workspace", "/sign-in", "/account-recovery"):
            target = WEB / "index.html"
        elif path.startswith("/cloud-app-assets/"):
            target = WEB / path.removeprefix("/cloud-app-assets/")
        else:
            self.send_error(404)
            return
        try:
            body = target.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format, *_args):
        pass


def run(screenshots: Path):
    screenshots.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), StaticHandler)
    Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    provider = "gemini"
    uploaded = []
    calculations = []
    claim_nodes = []
    gap_records = []
    challenge_runs = []
    comparison_runs = []
    synthesis_runs = []
    stress_runs = []
    experiment_plans = []
    semantic_runs = []
    literature_reviews = []
    research_workflows = []
    scientific_report_id = "00000000-0000-0000-0000-000000000096"
    semantic_indexes = {}
    history = [{"id": "00000000-0000-0000-0000-000000000020", "thread_id": "00000000-0000-0000-0000-000000000021", "question": "Which studies reported calibration drift?", "answer": "The selected papers report different forms of calibration drift. This interpretation needs human review.", "citation_ids": ["a" * 64 + ".1.1"], "created_at": "2026-12-03T12:00:00Z"}]
    browser_errors = []
    citation_id = "a" * 64 + ".1.1"
    papers = [
        {"id": "a" * 64, "document_id": DOCS[0], "filename": "field-study.pdf", "title": "Field study of calibration methods", "authors": "Rivera and Singh", "doi": "10.1000/example.1", "page_count": 12, "provenance": "server_verified", "created_at": "2026-12-02T12:00:00Z"},
        {"id": "b" * 64, "document_id": DOCS[1], "filename": "replication.pdf", "title": "Independent replication across sites", "authors": "Moretti and Tan", "doi": None, "page_count": 8, "provenance": "server_verified", "created_at": "2026-12-01T12:00:00Z"},
    ]
    papers_b = [{"id": "e" * 64, "document_id": "00000000-0000-0000-0000-00000000000c", "filename": "different-workspace.pdf", "title": "Workspace-specific study", "authors": "Private researcher", "doi": None, "page_count": 4, "provenance": "server_verified", "created_at": "2026-12-02T12:00:00Z"}]

    def response(route, payload, status=200, content_type="application/json"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        route.fulfill(status=status, body=body, content_type=content_type, headers={"Cache-Control": "no-store"})

    def api(route):
        request = route.request
        path = urlsplit(request.url).path
        method = request.method
        try:
            data = request.post_data_json if request.post_data else {}
        except Exception:
            data = {}
        if path == "/api/cloud/session":
            return response(route, {"csrf": "fixture-csrf"})
        if path == "/api/cloud/capabilities":
            return response(route, {"discovery": True, "lexical": True, "ingestion": True, "pdf_upload": {"max_bytes": 10485760, "max_pages": 24, "approved_files_only": False}, "citation_preview": True, "gemini": provider == "gemini", "research_ai": {"provider": provider, "status": "available", "embeddings": provider == "gemini"}, "document_embeddings": "cloudflare" if provider == "groq" else None, "pdf_reader": True, "research_desk": True, "saved_reports": True, "research_conversations": True, "paper_library": True, "account_entry": True, "numerical_records": True, "claim_graph": True, "research_gaps": True, "scientific_synthesis": True, "scientific_stress": True, "experiment_plans": True, "literature_reviews": True, "research_workflows": True, "scientific_reports": True})
        if path == "/api/cloud/workspaces":
            return response(route, [{"id": WORKSPACE, "title": "Reproducibility project", "theme": "light", "created_at": "2026-12-01T12:00:00Z"}, {"id": WORKSPACE_B, "title": "Private field project", "theme": "light", "created_at": "2026-12-01T12:01:00Z"}])
        alt_workspace = WORKSPACE_B in path
        scoped_papers = papers_b if alt_workspace else papers
        if path.endswith("/research-papers") and method == "GET":
            return response(route, scoped_papers)
        if path.endswith("/pdfs") and method == "GET":
            return response(route, {"documents": [item["document_id"] for item in scoped_papers] + ([] if alt_workspace else [item["id"] for item in uploaded])})
        if path.endswith("/pdfs/ingestion"):
            jobs = [{"document": paper["document_id"], "state": "ready", "attempts": 1} for paper in scoped_papers]
            if not alt_workspace:
                jobs.extend({"document": item["id"], "state": "ready", "attempts": 1} for item in uploaded)
            return response(route, {"jobs": jobs})
        if path.endswith("/semantic-index"):
            document = path.split("/")[-2]
            if method == "GET":
                indexed = semantic_indexes.get(document, 0)
                candidates = 2
                if document == DOCS[1] and indexed == 0:
                    return response(route, {"status": "inconsistent", "indexed_chunks": 1,
                        "candidate_chunks": 2, "coverage_percent": None, "manifest_indexed_chunks": 0,
                        "searchable_indexed_chunks": 2, "stale_indexed_chunks": 1,
                        "excluded_page_furniture": 0, "counts_consistent": False,
                        "diagnostic_code": "index_state_mismatch", "reindex_required": True,
                        "provider": "cloudflare"})
                status = "not_indexed" if indexed == 0 else "indexed" if indexed >= candidates else "partial"
                return response(route, {"status": status, "indexed_chunks": indexed, "candidate_chunks": candidates,
                                        "coverage_percent": round(indexed * 100 / candidates),
                                        "manifest_indexed_chunks": indexed, "searchable_indexed_chunks": indexed,
                                        "stale_indexed_chunks": 0, "counts_consistent": True,
                                        "diagnostic_code": None, "reindex_required": False,
                                        "provider": "cloudflare"})
            if method == "POST":
                assert data == {"embedding_provider": "cloudflare", "allow_external": True}
                semantic_indexes[document] = 2
                return response(route, {"indexed_chunks": 2, "provider": "cloudflare"})
            if method == "DELETE":
                semantic_indexes.pop(document, None)
                return response(route, {}, 204)
        if path.endswith("/pdfs/" + DOCS[0]) and method == "GET":
            return response(route, b"%PDF-fixture", 206, "application/pdf")
        if path.endswith("/pdfs") and method == "POST":
            name = request.headers.get("x-fixture-filename", f"Research upload {len(uploaded) + 1}.pdf")
            doc_id = f"00000000-0000-0000-0000-{(100 + len(uploaded)):012d}"
            paper_id = ("c" if not uploaded else "d") * 64
            uploaded.append({"id": doc_id, "title": name.removesuffix(".pdf"), "document_id": doc_id, "filename": name, "authors": None, "doi": None, "page_count": 2, "provenance": "server_verified", "created_at": "2026-12-04T12:00:00Z"})
            return response(route, {"id": doc_id}, status=202)
        if path.endswith("/research-history") and method == "GET":
            return response(route, history)
        if path.endswith("/research-workflows") and method == "GET":
            return response(route, [{"id": item["id"], "definition": item["definition"],
                "status": item["status"], "completed_steps": 0} for item in research_workflows])
        if path.endswith("/research-workflows") and method == "POST":
            stages = ['claim','gap','challenge','synthesis','stress','experiment']
            item = {"id": "00000000-0000-0000-0000-000000000095",
                    "definition": data, "status": "running", "revision": 0, "events": [],
                    "progress": [{"id": stage, "depends_on": [] if index == 0 else [stages[index-1]],
                        "state": "ready" if index == 0 else "blocked", "artifact_id": None,
                        "citation_ids": [], "decision": None, "attempts": 0, "ready": index == 0}
                        for index, stage in enumerate(stages)]}
            research_workflows.append(item)
            return response(route, {"id": item["id"]}, 201)
        if "/research-workflows/" in path and method == "GET":
            return response(route, research_workflows[0])
        if path.endswith("/literature-reviews") and method == "GET":
            return response(route, [{"id": item["id"], "title": item["protocol"]["title"],
                                     "revision": 1, "paper_count": len(item["papers"])} for item in literature_reviews])
        if path.endswith("/literature-reviews") and method == "POST":
            item = {"id": "00000000-0000-0000-0000-000000000093", "revision": 1,
                    "protocol": data["protocol"], "papers": [paper | {"suspected_duplicate_of": None}
                    for paper in papers if paper["id"] in data["paper_ids"]],
                    "screenings": [], "extractions": [], "syntheses": [],
                    "progress": {"awaiting_screening": len(data["paper_ids"]), "included": 0,
                                 "excluded": 0, "duplicate": 0, "requires_full_text": 0, "unresolved": 0}}
            literature_reviews.append(item)
            return response(route, {"id": item["id"]}, 201)
        if "/literature-reviews/" in path and method == "GET":
            return response(route, literature_reviews[0])
        if path.endswith("/research-budget") and method == "GET":
            return response(route, {"reason": None, "retry_at": None, "reset_at": "2030-01-01T08:00:00Z",
                                    "requests_remaining": 14, "tokens_remaining": 32000, "minute_tokens_remaining": 7000})
        if path.endswith("/research-assistant") and method == "POST":
            assert data.get("query")
            if data["query"] == "Exercise the rolling limit":
                retry_at = (datetime.now(timezone.utc) + timedelta(seconds=45)).isoformat()
                return response(route, {"mode": "evidence", "ai_state": "budget_exhausted", "evidence": [],
                    "budget": {"reason": "rolling_minute_requests", "retry_at": retry_at,
                               "reset_at": "2030-01-01T08:00:00Z", "requests_remaining": 12,
                               "tokens_remaining": 28000, "minute_tokens_remaining": 1500}})
            answer = ("Fixture answer: the first study reports calibration drift under the stated conditions."
                      if data.get("allow_external") else "")
            if answer and provider == "groq":
                answer = f"### Contribution\n\n{answer} [1]\n\nThe change was $4.2\\%$."
            history.append({"id": "00000000-0000-0000-0000-000000000023", "thread_id": "00000000-0000-0000-0000-000000000021", "question": data["query"], "answer": answer, "citation_ids": [citation_id], "created_at": "2026-12-04T12:00:00Z"})
            actual_retrieval = "hybrid" if data.get("embedding_provider") == "cloudflare" else data.get("retrieval")
            return response(route, {"mode": "external" if data.get("allow_external") else "evidence", "answer": answer, "evidence_state": "support_unverified", "retrieval": actual_retrieval, "keyword_results": 2, "semantic_results": 1 if data.get("embedding_provider") == "cloudflare" else 0, "retrieval_fallback_reason": None, "thread_id": "00000000-0000-0000-0000-000000000021", "evidence": [{"id": citation_id, "paper_id": papers[0]["id"], "document_id": DOCS[0], "page": 1, "bbox": [10, 10, 120, 40], "section": "Results", "kind": "text", "quote": "The calibration error increased by 4.2% under the high-humidity condition.", "provenance": "server_verified"}]})
        if path.endswith("/embeddings"):
            assert data.get("allow_external") is True
            return response(route, {}, 204)
        if path.endswith("/discovery"):
            assert data.get("allow_external") is True
            return response(route, {"records": [{"provider": "crossref", "identifier": "10.1000/example.2", "doi": "10.1000/example.2", "title": "A second study of calibration drift", "authors": ["A. Rivera"], "publication_year": 2024, "abstract": "Generated browser fixture record only.", "landing_url": "https://doi.org/10.1000/example.2", "access": "abstract_available"}], "providers": [{"provider": "crossref", "status": "ok"}], "cached": False})
        if path.endswith("/reporting-comparison"):
            selected = [paper for paper in papers if paper["id"] in data.get("paper_ids", [])]
            item = {"key": "methods", "label": "Study methods", "state": "partially_reported", "evidence": {"page": 1, "quote": "Methods were documented in the study protocol."}}
            return response(route, {"rubric_version": 1, "comparisons": [{"paper": paper, "coverage": {"passages_examined": 12}, "items": [item]} for paper in selected]})
        if path.endswith("/citations/" + citation_id):
            return response(route, {"id": citation_id, "paper_id": papers[0]["id"],
                "document_id": DOCS[0], "page": 1, "bbox": [10, 10, 120, 40],
                "section": "Results", "kind": "text",
                "quote": "The calibration error increased by 4.2% under the high-humidity condition.",
                "provenance": "server_verified"})
        if path.endswith("/evidence-search"):
            return response(route, [{"id": citation_id, "paper_id": papers[0]["id"], "document_id": DOCS[0], "page": 1, "bbox": [10, 10, 120, 40], "section": "Results", "kind": "text", "quote": "The calibration error increased by 4.2% under the high-humidity condition.", "provenance": "server_verified"}])
        if path.endswith("/scientific-reports") and method == "GET":
            return response(route, [{"id": scientific_report_id, "title": "Calibration scientific report",
                "revision": 1, "source_count": 1}])
        if path.endswith("/scientific-reports/" + scientific_report_id) and method == "GET":
            return response(route, {"id": scientific_report_id, "revision": 1,
                "paper_ids": [papers[0]["id"]], "inputs": [{"kind": "claim", "id": "00000000-0000-0000-0000-000000000050"}],
                "reviews": [], "snapshot": {"title": "Calibration scientific report",
                "objective": "Inspect cited calibration evidence.", "interpretation": "Further replication is needed.",
                "paper_ids": [papers[0]["id"]], "papers": [{"id": papers[0]["id"], "title": papers[0]["title"]}],
                "sections": [{"kind": "claim", "label": "Claim", "id": "00000000-0000-0000-0000-000000000050",
                    "summary": "Calibration error increased under high humidity.", "review_state": "confirmed",
                    "citation_ids": [citation_id]}],
                "citations": [{"id": citation_id, "paper_id": papers[0]["id"], "page": 1,
                    "section": "Results", "quote": "The calibration error increased by 4.2%."}],
                "dependencies": [{"artifact_kind": "claim", "citation_ids": [citation_id]}],
                "uncertainty": "The evidence is limited to the selected corpus.",
                "limitations": ["No pooled effect was calculated."]}})
        if "/scientific-reports/" in path and "/exports/" in path:
            return route.fulfill(status=200, body="# Calibration scientific report\n\nField study of calibration methods, p. 1",
                content_type="text/markdown", headers={"Content-Disposition": "attachment; filename=scientific-report.md"})
        if path.endswith("/evidence-reports") and method == "GET":
            return response(route, [{"id": "00000000-0000-0000-0000-000000000030", "title": "Calibration evidence", "query": "Which studies reported calibration drift?", "source_count": 1, "created_at": "2026-12-03T12:00:00Z"}])
        if path.endswith("/evidence-reports") and method == "POST":
            return response(route, {"id": "00000000-0000-0000-0000-000000000031"}, 201)
        if "/evidence-reports/" in path:
            return response(route, {"id": path.rsplit("/", 1)[-1], "title": "Calibration evidence", "query": "Question", "source_count": 1, "created_at": "2026-12-03T12:00:00Z", "evidence": [{"id": citation_id, "paper_id": papers[0]["id"], "document_id": DOCS[0], "page": 1, "bbox": [10, 10, 120, 40], "section": "Results", "kind": "text", "quote": "The calibration error increased by 4.2% under the high-humidity condition.", "provenance": "server_verified"}]})
        if path.endswith("/numbers"):
            return response(route, {"citation_id": citation_id, "page": 1, "tokens": ["4.2%"], "truncated": False})
        if path.endswith("/numerical-records") and method == "GET":
            return response(route, calculations)
        if path.endswith("/numerical-records") and method == "POST":
            assert data["operation"] == "convert" and data["target_unit"] == "fraction"
            assert data["operands"] == [{"source_id": citation_id, "original": "4.2%", "unit": "%"}]
            calculations.append({"id": "00000000-0000-0000-0000-000000000040", "operation": "convert",
                "formula": "value × source scale / target scale", "result": {"value": "0.042", "unit": "fraction"},
                "operands": [{"original": "4.2%", "source": {"id": citation_id, "page": 1}}],
                "limitations": ["Arithmetic uses the reported point value."]})
            return response(route, calculations[-1], 201)
        if path.endswith("/claim-candidates") and method == "POST":
            assert data["paper_ids"] == [papers[0]["id"]]
            return response(route, {"candidates": [{"citation_id": citation_id, "paper_id": papers[0]["id"],
                "page": 1, "section": "Results", "statement": "The calibration error increased by 4.2% under the high-humidity condition."}]})
        if path.endswith("/table-result-candidates") and method == "POST":
            assert data == {"paper_id": papers[0]["id"], "page": 1}
            return response(route, {"candidates": [{"citation_id": citation_id,
                "score_citation_id": citation_id, "paper_id": papers[0]["id"], "page": 1,
                "section": "Results", "statement": "The calibration error increased by 4.2% under the high-humidity condition.",
                "row_label": "Baseline", "column_heading": "Error rate",
                "context": {"numerical_result": "4.2%"},
                "context_sources": {"numerical_result": citation_id},
                "table_links": {"row_label": citation_id, "column_heading": citation_id,
                                "table_caption": citation_id}}]})
        if path.endswith("/claim-graph") and method == "GET":
            return response(route, {"claims": claim_nodes, "edges": []})
        if path.endswith("/claim-comparison-runs") and method == "GET":
            return response(route, comparison_runs)
        if path.endswith("/claim-comparison-runs") and method == "POST":
            result = {"relationship": "insufficient_evidence", "compatibility_state": "undetermined",
                "explanation": "Required experimental information is missing or ambiguous.",
                "required_information": ["metric"], "numeric": {"status": "comparison_not_permitted"},
                "limitation": "Context matching is literal and requires researcher review.",
                "left_citation_id": citation_id, "right_citation_id": "b" * 64 + ".1.1",
                "result_comparison": {"verdict": "Insufficient evidence",
                    "reasons": ["Evaluation split is not reported consistently for both results."],
                    "performance_winner": None,
                    "limitation": "Matching disclosed fields does not establish statistical superiority.",
                    "profiles": [
                        {"paper_id": papers[0]["id"], "citation_id": citation_id, "page": 1,
                         "section": "Results", "fields": {"dataset": "Trial", "evaluation_split": "Not reported"}},
                        {"paper_id": papers[1]["id"], "citation_id": "b" * 64 + ".1.1", "page": 1,
                         "section": "Results", "fields": {"dataset": "Trial", "evaluation_split": "Not reported"}}]},
                "findings": [{"facet": "metric", "state": "unknown"}]}
            comparison_runs.append({"id": "00000000-0000-0000-0000-000000000064",
                "left_id": data["source_id"], "right_id": data["target_id"], "result": result, "reviews": []})
            return response(route, {"id": comparison_runs[-1]["id"], "result": result}, 201)
        if "/claim-comparison-runs/" in path and path.endswith("/reviews") and method == "POST":
            comparison_runs[0]["reviews"].insert(0, data | {"created_at": "2026-12-03T12:03:00Z"})
            return response(route, {}, 204)
        if path.endswith("/semantic-comparisons") and method == "GET":
            return response(route, semantic_runs)
        if path.endswith("/semantic-comparisons") and method == "POST":
            assert data["allow_external"] is True and data["external_provider"] == provider
            record = {"id": "00000000-0000-0000-0000-000000000068",
                "left_citation_id": citation_id, "right_citation_id": "b" * 64 + ".1.1",
                "citation_ids": [citation_id, "b" * 64 + ".1.1"],
                "provider": provider, "model": "fixture-model", "assessment": "The studies differ in scope; a contradiction is unverified.",
                "deterministic": {"explanation": "Literal context differs.", "limitation": "Review full protocols."},
                "reviews": []}
            semantic_runs.append(record)
            return response(route, record, 201)
        if "/semantic-comparisons/" in path and path.endswith("/reviews") and method == "POST":
            semantic_runs[0]["reviews"].insert(0, data)
            return response(route, {}, 204)
        if path.endswith("/research-gaps") and method == "GET":
            return response(route, gap_records)
        if path.endswith("/research-gap-challenges") and method == "GET":
            return response(route, challenge_runs)
        if path.endswith("/research-gap-dependencies") and method == "GET":
            return response(route, {"version": "gap-dependency-v1", "truncated": False,
                "limitation": "This lineage covers saved gap hypotheses and private-paper challenges only.",
                "nodes": [{"id": "passage:" + citation_id, "kind": "passage", "citation_id": citation_id}],
                "edges": ([{"child": "gap:" + gap_records[0]["id"], "parent": "passage:" + citation_id,
                           "role": "reported_limitation_or_future_work"}] if gap_records else [])})
        if path.endswith("/scientific-dependencies") and method == "GET":
            return response(route, {"version": "scientific-dependency-v1", "truncated": False,
                "limitation": "Lineage covers persisted scientific artifacts.",
                "nodes": [{"id": "passage:" + citation_id, "kind": "passage", "citation_id": citation_id}],
                "edges": ([{"child": "synthesis:" + synthesis_runs[0]["id"],
                           "parent": "passage:" + citation_id, "role": "exact_matrix_evidence"}]
                          if synthesis_runs else [])})
        if path.endswith("/scientific-stress") and method == "GET":
            return response(route, [{"id": item["id"], "claim_id": item["payload"]["claim_id"],
                "conclusion": item["payload"]["conclusion"], "scope": item["payload"]["scope"],
                "created_at": "2026-12-05T12:10:00Z", "reviews": item["reviews"]} for item in stress_runs])
        if path.endswith("/scientific-stress") and method == "POST":
            result = {"claim_id": data["claim_id"], "conclusion": "The calibration error increased by 4.2% under high humidity.",
                "scope": data["paper_ids"], "source_ids": [citation_id, "b" * 64 + ".1.1"],
                "anchor": {"citation_id": citation_id, "page": 1,
                    "quote": "The calibration error increased by 4.2% under high humidity."},
                "lanes": {"support": [], "conflict": [{"citation_id": "b" * 64 + ".1.1",
                    "paper_id": papers[1]["id"], "page": 1, "section": "Results",
                    "quote": "An independent replication found a different calibration trend.",
                    "matched_terms": ["calibration"], "lane_cues": ["opposite"],
                    "status": "candidate_requires_researcher_review"}],
                    "qualification": [], "alternative": [], "limitations": []},
                "interpretation": "Lane matches are possible evidence, not verified support or contradiction."}
            item = {"id": "00000000-0000-0000-0000-000000000067", "payload": result, "reviews": []}
            stress_runs.append(item)
            return response(route, {"id": item["id"], "payload": result}, 201)
        if "/scientific-stress/" in path and method == "GET":
            return response(route, {"id": stress_runs[0]["id"], "payload": stress_runs[0]["payload"]})
        if "/scientific-stress/" in path and path.endswith("/reviews") and method == "POST":
            stress_runs[0]["reviews"].insert(0, data)
            return response(route, {}, 204)
        if path.endswith("/experiment-plans") and method == "GET":
            return response(route, [{"id": item["id"], "question": item["snapshot"]["fields"]["question"]["text"],
                "scope": item["snapshot"]["paper_ids"], "stale": False,
                "created_at": "2026-12-06T10:00:00Z"} for item in experiment_plans])
        if path.endswith("/experiment-plans") and method == "POST":
            assert data["gap_id"] == gap_records[0]["id"]
            snapshot = {"paper_ids": data["paper_ids"], "fields": {key: {"text": value, "kind": "researcher_authored"}
                for key, value in data["fields"].items()}, "source_ids": [citation_id],
                "premises": [{"id": citation_id, "paper_id": papers[0]["id"], "page": 1,
                    "section": "Limitations", "quote": "The study was limited to one dataset."}],
                "checklist": [{"field": "method", "state": "missing"}],
                "suggestions": [], "limitations": ["This is a proposed experiment, not an executed study."]}
            item = {"id": "00000000-0000-0000-0000-000000000069", "snapshot": snapshot,
                    "gap_id": data["gap_id"], "previous_id": None, "stale": False, "reviews": []}
            experiment_plans.append(item)
            return response(route, item, 201)
        if "/experiment-plans/" in path and method == "GET":
            return response(route, experiment_plans[0])
        if "/experiment-plans/" in path and path.endswith("/reviews") and method == "POST":
            experiment_plans[0]["reviews"].insert(0, data)
            return response(route, {}, 204)
        if path.endswith("/scientific-syntheses") and method == "GET":
            return response(route, [{"id": item["id"], "scope": item["payload"]["scope"],
                "papers": item["payload"]["papers"], "dimensions": len(item["payload"]["rows"]),
                "created_at": "2026-12-05T12:00:00Z", "reviews": item["reviews"]} for item in synthesis_runs])
        if path.endswith("/scientific-syntheses") and method == "POST":
            matrix = {"scope": data["paper_ids"], "papers": [{"id": paper["id"], "title": paper["title"],
                "authors": paper["authors"]} for paper in papers if paper["id"] in data["paper_ids"]],
                "rows": [{"key": "results", "label": "Reported numerical results", "cells": [
                    {"paper_id": paper["id"], "state": "available", "entries": [{"text": "The reported calibration result varies by site.",
                      "kind": "reported_passage_candidate", "citations": [{"id": paper["id"] + ".1.1", "page": 1,
                      "section": "Results", "quote": "The reported calibration result varies by site."}]}]}
                    for paper in papers if paper["id"] in data["paper_ids"]]}],
                "comparisons": [], "sampled": {"claims": 2, "candidate_pairs_considered": 1},
                "interpretation": "This matrix describes selected papers and sampled exact passages."}
            record = {"id": "00000000-0000-0000-0000-000000000066", "payload": matrix, "reviews": []}
            synthesis_runs.append(record)
            return response(route, {"id": record["id"], "payload": matrix}, 201)
        if "/scientific-syntheses/" in path and method == "GET":
            return response(route, {"id": synthesis_runs[0]["id"], "payload": synthesis_runs[0]["payload"]})
        if "/scientific-syntheses/" in path and path.endswith("/reviews") and method == "POST":
            synthesis_runs[0]["reviews"].insert(0, data)
            return response(route, {}, 204)
        if "/research-gaps/" in path and path.endswith("/challenges") and method == "POST":
            challenge_runs.append({"id": "00000000-0000-0000-0000-000000000062",
                "gap_id": gap_records[0]["id"], "query": '"calibration" OR "dataset"',
                "status": "searched_private_corpus", "created_at": "2026-12-03T12:01:00Z",
                "candidates": [{"id": "00000000-0000-0000-0000-000000000063",
                    "citation_id": "b" * 64 + ".1.1", "matched_terms": ["calibration"],
                    "screening_hint": "requires_full_text_review",
                    "source": {"id": "b" * 64 + ".1.1", "page": 1, "section": "Evaluation",
                        "quote": "Independent calibration was tested across three sites."}, "screenings": []}]})
            return response(route, {"id": challenge_runs[-1]["id"], "candidate_count": 1}, 201)
        if "/research-gap-challenges/" in path and path.endswith("/screenings") and method == "POST":
            challenge_runs[0]["candidates"][0]["screenings"].insert(0,
                data | {"created_at": "2026-12-03T12:02:00Z"})
            return response(route, {}, 204)
        if path.endswith("/research-gaps") and method == "POST":
            gap_records.append({"id": "00000000-0000-0000-0000-000000000060", "claim_id": data["claim_id"],
                "citation_id": citation_id, "scope": data["paper_ids"],
                "proposal": {"hypothesis": "The reported limitation may remain open within these selected papers.",
                    "reported_wording": "one dataset", "research_question": "Which studies address this limitation?",
                    "uncertainty": "A bounded search cannot establish global novelty.",
                    "missing_information": ["setting"],
                    "search_plan": [{"provider": "crossref", "query": "calibration external validation"}]},
                "source": {"id": citation_id, "page": 1, "section": "Limitations",
                    "quote": "The study was limited to one dataset."}, "reviews": []})
            return response(route, {"id": gap_records[-1]["id"]}, 201)
        if "/research-gaps/" in path and path.endswith("/reviews") and method == "POST":
            gap_records[0]["reviews"].insert(0, data | {"created_at": "2026-12-03T12:00:00Z"})
            return response(route, {}, 204)
        if path.endswith("/claim-graph") and method == "POST":
            assert data["citation_id"] == citation_id
            claim_nodes.append(data | {"id": "00000000-0000-0000-0000-000000000050", "paper_id": papers[0]["id"],
                                       "page": 1, "section": "Results", "reviews": []})
            return response(route, {"id": claim_nodes[-1]["id"]}, 201)
        if "/claim-graph/" in path and path.endswith("/reviews") and method == "POST":
            claim_nodes[0]["reviews"].insert(0, data | {"created_at": "2026-12-03T12:00:00Z"})
            return response(route, {}, 204)
        if path.endswith("/sign-out"):
            return response(route, {}, 204)
        if method == "DELETE":
            return response(route, {}, 204)
        if "/preview" in path:
            return response(route, PNG, content_type="image/png")
        if method == "PATCH":
            return response(route, {"id": WORKSPACE, "title": data.get("title", "Reproducibility project"), "theme": data.get("theme", "light"), "created_at": "2026-12-01T12:00:00Z"})
        return response(route, {"error": f"Unmapped fixture API: {method} {path}"}, 404)

    with sync_playwright() as playwright:
        import os
        executable = os.environ.get("RPN_CHROMIUM_EXECUTABLE")
        browser = playwright.chromium.launch(executable_path=executable, headless=True) if executable else playwright.chromium.launch(headless=True)
        for width, height in ((1440, 960), (768, 1024), (390, 844)):
            provider = "groq" if width == 768 else "gemini"
            history[:] = [{"id": "00000000-0000-0000-0000-000000000020", "thread_id": "00000000-0000-0000-0000-000000000021", "question": "Which studies reported calibration drift?", "answer": "The selected papers report different forms of calibration drift. This interpretation needs human review.", "citation_ids": [citation_id], "created_at": "2026-12-03T12:00:00Z"}]
            context = browser.new_context(viewport={"width": width, "height": height}, accept_downloads=True)
            page = context.new_page()
            page.on("pageerror", lambda error: browser_errors.append(str(error)))
            page.route("**/api/cloud/**", api)
            page.route("**/api/cloud/workspaces/**", api)
            page.goto(origin + "/workspace", wait_until="networkidle")
            expect(page.get_by_role("heading", name="Good research starts with a better question.")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            if width == 1440:
                page.get_by_role("button", name="Switch workspace").click()
                page.get_by_role("menuitem", name="Private field project").click()
                expect(page.get_by_text("Workspace-specific study", exact=True)).to_be_visible()
                expect(page.get_by_text("Field study of calibration methods", exact=True)).to_have_count(0)
                page.get_by_role("button", name="Switch workspace").click()
                page.get_by_role("menuitem", name="Reproducibility project").click()
                expect(page.get_by_text("Field study of calibration methods", exact=True)).to_be_visible()
            if width == 1440:
                page.screenshot(path=str(screenshots / "fixture-dashboard-desktop.png"), full_page=True)
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Paper library").click()
            expect(page.get_by_role("heading", name="Paper library")).to_be_visible()
            expect(page.get_by_role("heading", name="Field study of calibration methods")).to_be_visible()
            if width == 390:
                page.screenshot(path=str(screenshots / "fixture-library-mobile.png"), full_page=True)
            if width == 768:
                expect(page.get_by_text("Index mismatch · eligible 1 · stale 1 · searchable 2 · manifest 0")).to_be_visible()
                page.screenshot(path=str(screenshots / "fixture-index-mismatch-tablet.png"), full_page=True)
            if width == 1440:
                page.screenshot(path=str(screenshots / "fixture-library-populated.png"), full_page=True)
                page.get_by_role("button", name="Search workspace").click()
                page.get_by_placeholder("Jump to a workspace or tool…").fill("field study")
                page.locator(".command-options button").filter(has_text="Field study of calibration methods").first.click()
                expect(page.get_by_role("heading", name="Paper library")).to_be_visible()
                page.get_by_role("button", name="Close PDF reader").click()
            if width == 1440:
                page.get_by_role("button", name="Upload papers").click()
                expect(page.get_by_role("dialog", name="Upload research papers")).to_be_visible()
                page.screenshot(path=str(screenshots / "fixture-upload-dialog.png"), full_page=True)
                page.locator(".upload-dialog input[type=file]").set_input_files({"name": "new-paper.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.7\nfixture"})
                expect(page.get_by_role("dialog").get_by_text("Ready for research")).to_be_visible()
                page.get_by_role("button", name="Close upload dialog").click()
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Research assistant").click()
            expect(page.get_by_role("heading", name="Research assistant")).to_be_visible()
            if width == 390:
                page.locator(".mobile-source-picker").locator("summary").click()
                page.locator(".mobile-source-options").get_by_role("checkbox", name="Field study of calibration methods").check()
            else:
                page.get_by_role("checkbox", name="Field study of calibration methods").check()
            page.locator(".consent-toggle input").first.check()
            if provider == "groq":
                page.get_by_label("Send selected public-paper excerpts for indexing and research questions for semantic search to Cloudflare Workers AI.").check()
                page.get_by_label("Retrieval strategy").select_option("hybrid")
                page.get_by_role("button", name="Index selected papers").click()
                expect(page.get_by_role("status").filter(has_text="Indexed 1 paper · 2 passages embedded.")).to_be_visible()
                expect(page.get_by_text("Semantic index ready · 2/2 chunks · 100%", exact=True)).to_be_visible()
            question = page.get_by_role("textbox", name="Ask a research question")
            question.fill("Which condition increased calibration error?")
            with page.expect_request(lambda req: req.url.endswith("/research-assistant") and req.method == "POST") as sent:
                page.get_by_role("button", name="Ask " + ("Groq" if provider == "groq" else "Gemini")).click()
            assert sent.value.post_data_json["external_provider"] == provider
            if provider == "groq":
                assert sent.value.post_data_json["retrieval"] == "hybrid"
                assert sent.value.post_data_json["embedding_provider"] == "cloudflare"
                assert sent.value.post_data_json["allow_external"] is True
                expect(page.locator(".retrieval-diagnostics code")).to_have_text("hybrid")
                page.locator(".retrieval-diagnostics").scroll_into_view_if_needed()
                expect(page.locator(".retrieval-diagnostics")).to_be_visible()
                expect(page.locator(".retrieval-diagnostics")).to_contain_text("Keyword passages considered")
                expect(page.locator(".retrieval-diagnostics")).to_contain_text("Semantic matches")
                expect(page.locator(".retrieval-diagnostics")).to_contain_text("None")
                page.screenshot(path=str(screenshots / "fixture-bge-assistant-tablet.png"), full_page=True)
                expect(page.get_by_role("button", name="Add to semantic index")).to_have_count(0)
                expect(page.get_by_text("14 requests", exact=False)).to_be_visible()
            answer_locator = page.get_by_text("Fixture answer: the first study reports calibration drift under the stated conditions.")
            expect(answer_locator.first).to_be_visible()
            expect(answer_locator).to_have_count(1)
            expect(page.get_by_text("Which condition increased calibration error?", exact=True)).to_have_count(1)
            expect(page.locator(".evidence-state")).to_have_count(1)
            expect(page.locator(".evidence-results").get_by_text("The calibration error increased by 4.2% under the high-humidity condition.")).to_be_visible()
            if provider == "groq":
                expect(page.get_by_role("heading", name="Contribution")).to_be_visible()
                expect(page.locator(".answer-markdown math")).to_be_visible()
                page.get_by_role("button", name="Remove selected indexes").click()
                expect(page.get_by_role("status").filter(has_text="Verified zero indexed chunks; the original PDF remains available.")).to_be_visible()
                expect(page.get_by_text("Semantic index not created · 0/2 chunks · 0%", exact=True).first).to_be_visible()
                page.get_by_role("button", name="Inspect evidence 1", exact=True).click()
                with page.expect_download() as exported:
                    page.locator(".turn").filter(has=page.get_by_role("heading", name="Contribution")).get_by_role(
                        "button", name="Download Markdown", exact=True).click()
                assert exported.value.suggested_filename == "research-answer.md"
                contents = exported.value.path().read_text()
                assert "Rivera and Singh" in contents and "Field study of calibration methods" in contents
                assert "https://doi.org/10.1000/example.1" in contents and "[Source 1](#reference-1)" in contents
                assert citation_id not in contents and DOCS[0] not in contents
                question.fill("Exercise the rolling limit")
                page.get_by_role("button", name="Ask Groq").click()
                expect(page.get_by_role("button", name="Ask Groq")).to_be_disabled()
                expect(page.get_by_text("Try again at", exact=False)).to_be_visible()
            if width == 1440:
                page.screenshot(path=str(screenshots / "fixture-assistant-desktop.png"), full_page=True)
            if width == 390:
                page.screenshot(path=str(screenshots / "fixture-assistant-mobile.png"), full_page=True)
            if width == 1440:
                page.locator(".consent-toggle input").check()
                page.get_by_role("button", name="Add to semantic index").click()
                expect(page.get_by_text("Verified passage added to the workspace semantic index.")).to_be_visible()
                page.get_by_label("Mode", exact=True).select_option("evidence")
                expect(page.locator(".consent-toggle")).to_have_count(0)
                question.fill("Inspect evidence without Gemini")
                with page.expect_request(lambda req: req.url.endswith("/research-assistant") and req.method == "POST") as sent:
                    page.get_by_role("button", name="Search evidence", exact=True).click()
                assert sent.value.post_data_json["allow_external"] is False
                assert sent.value.post_data_json["retrieval"] == "lexical"
                expect(page.get_by_text("Evidence search only · No external provider was contacted.", exact=False)).to_be_visible()
                page.get_by_label("Mode", exact=True).select_option("assistant")
                expect(page.locator(".consent-toggle input")).not_to_be_checked()
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Study comparison").click()
            page.locator(".selection-row input").nth(0).check()
            page.locator(".selection-row input").nth(1).check()
            page.get_by_role("button", name="Compare 2 papers").click()
            expect(page.get_by_role("heading", name="Reporting signals")).to_be_visible()
            if width == 1440:
                page.screenshot(path=str(screenshots / "fixture-study-comparison.png"), full_page=True)
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Literature discovery").click()
            page.get_by_role("textbox", name="Search workspace").count()
            discovery_input = page.get_by_placeholder("Topic, paper title, or DOI")
            discovery_input.fill("calibration drift")
            page.get_by_label("Send search terms to Crossref.").check()
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.get_by_role("heading", name="A second study of calibration drift")).to_be_visible()
            if width == 1440:
                page.screenshot(path=str(screenshots / "fixture-discovery.png"), full_page=True)
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Evidence reports").click()
            expect(page.get_by_role("heading", name="Calibration evidence")).to_be_visible()
            if width == 1440:
                page.screenshot(path=str(screenshots / "fixture-reports.png"), full_page=True)
                for extension in ("md", "json", "html", "csv", "bib", "ris"):
                    with page.expect_download() as download_info:
                        page.get_by_label("Export Calibration evidence").select_option(extension)
                    assert download_info.value.suggested_filename.endswith("." + extension)
                    contents = download_info.value.path().read_text()
                    assert "Field study of calibration methods" in contents and citation_id not in contents
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Research history").click()
            expect(page.get_by_role("heading", name="Research history")).to_be_visible()
            if width == 1440:
                page.screenshot(path=str(screenshots / "fixture-history.png"), full_page=True)
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            if width == 1440:
                page.get_by_role("button", name="Literature reviews").click()
                expect(page.get_by_role("heading", name="Systematic literature reviews")).to_be_visible()
                page.get_by_label("Review title").fill("Calibration evidence review")
                page.get_by_label("Objectives").fill("Compare selected calibration papers.")
                page.get_by_label("Research questions · one per line").fill("What calibration effects are reported?")
                page.get_by_label("Inclusion criteria · one per line").fill("Measured calibration")
                page.get_by_label("Exclusion criteria · one per line").fill("No calibration data")
                page.get_by_label("Field study of calibration methods").check()
                page.get_by_role("button", name="Create review").click()
                expect(page.get_by_text("Review protocol saved.", exact=False)).to_be_visible()
                expect(page.get_by_text("awaiting screening 1", exact=False)).to_be_visible()
                page.screenshot(path=str(screenshots / "fixture-literature-review.png"), full_page=True)
                page.get_by_role("button", name="Research workflows").click()
                expect(page.get_by_role("heading", name="Research workflows")).to_be_visible()
                page.get_by_label("Title", exact=True).fill("Calibration workflow")
                page.get_by_label("Research objective").fill("Trace exact calibration evidence through review.")
                page.get_by_label("Field study of calibration methods").check()
                page.get_by_role("button", name="Create workflow").click()
                expect(page.get_by_text("Workflow saved.", exact=False)).to_be_visible()
                expect(page.get_by_role("heading", name="Claim", exact=False)).to_be_visible()
                page.get_by_role("heading", name="Claim", exact=False).scroll_into_view_if_needed()
                page.screenshot(path=str(screenshots / "fixture-research-workflow.png"), full_page=True)
                page.get_by_role("button", name="Scientific reports").click()
                expect(page.get_by_role("heading", name="Scientific reports", exact=True)).to_be_visible()
                page.get_by_role("button", name="Open report").click()
                expect(page.get_by_text("Calibration error increased under high humidity.")).to_be_visible()
                expect(page.get_by_text("No pooled effect was calculated.")).to_be_visible()
                assert page.get_by_role("link", name="MD").get_attribute("href").endswith(
                    f"/scientific-reports/{scientific_report_id}/exports/md")
                page.get_by_role("heading", name="Calibration scientific report").last.scroll_into_view_if_needed()
                page.locator(".scientific-reports .claim-panel").last.screenshot(
                    path=str(screenshots / "fixture-scientific-report.png"))
            page.get_by_role("button", name="Scientific engine").click()
            expect(page.get_by_role("heading", name="Scientific claims")).to_be_visible()
            expect(page.get_by_role("heading", name="Scientific engine status")).to_be_visible()
            expect(page.get_by_text("Keyword search for possible counterevidence in selected workspace papers; matches are not verified contradictions", exact=True)).to_be_visible()
            expect(page.get_by_text("Persistent cited research-gap hypotheses and append-only researcher reviews", exact=True)).to_be_visible()
            if width == 1440:
                page.get_by_role("heading", name="Find a reported table result").locator("..").get_by_label("Paper").select_option(papers[0]["id"])
                page.get_by_role("button", name="Find table cells").click()
                expect(page.get_by_text("Baseline · Error rate")).to_be_visible()
                page.get_by_role("button", name="Prepare result").click()
                expect(page.locator(".claim-draft .claim-context-grid label").filter(has_text="Reported value").locator("input").first).to_have_value("4.2%")
                page.screenshot(path=str(screenshots / "fixture-table-result-1440.png"), full_page=True)
                page.get_by_role("checkbox", name="Field study of calibration methods").check()
                page.get_by_role("button", name="Extract from selected papers").click()
                page.get_by_role("button", name="Prepare claim 1").click()
                page.get_by_role("button", name="Save claim", exact=True).click()
                page.get_by_role("button", name="Review", exact=True).click()
                page.get_by_label("Review decision").select_option("confirmed")
                page.get_by_label("Review rationale").fill("The PDF reports the exact candidate statement.")
                page.get_by_role("button", name="Save review").click()
                expect(page.get_by_text("1 saved review", exact=True)).to_be_visible()
                claim_nodes.append({"id": "00000000-0000-0000-0000-000000000061",
                    "citation_id": citation_id, "paper_id": papers[0]["id"],
                    "statement": "The study was limited to one dataset.",
                    "context": {"limitation": "one dataset"}, "reviews": []})
                claim_nodes.append({"id": "00000000-0000-0000-0000-000000000065",
                    "citation_id": "b" * 64 + ".1.1", "paper_id": papers[1]["id"],
                    "statement": "The independent replication reported calibration drift across sites.",
                    "context": {}, "reviews": []})
                page.reload()
                page.get_by_role("button", name="Scientific engine").click()
                page.get_by_label("First claim").select_option("00000000-0000-0000-0000-000000000050")
                page.get_by_label("Second claim").select_option("00000000-0000-0000-0000-000000000065")
                page.get_by_role("button", name="Analyze and save disclosed context").click()
                page.get_by_role("checkbox", name="I consent to send these two source passages to gemini for this assessment.").check()
                page.get_by_role("button", name="Assess and save with gemini").click()
                page.get_by_text("1 semantic assessments").click()
                expect(page.get_by_text("The studies differ in scope; a contradiction is unverified.")).to_be_visible()
                expect(page.get_by_text("1 saved comparison runs")).to_be_visible()
                expect(page.get_by_text("Reported result comparability: Insufficient evidence").first).to_be_visible()
                expect(page.get_by_text("Not reported").first).to_be_visible()
                expect(page.get_by_role("button", name="Inspect result 1 source · p. 1").first).to_be_visible()
                if width == 1440:
                    page.screenshot(path=str(screenshots / "fixture-result-comparison-1440.png"), full_page=True)
                page.get_by_role("button", name="Inspect result 1 source · p. 1").first.click()
                expect(page.get_by_text("The calibration error increased by 4.2% under the high-humidity condition.").first).to_be_visible()
            page.screenshot(path=str(screenshots / f"fixture-claims-{width}.png"), full_page=True)
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Research gaps").click()
            expect(page.get_by_role("heading", name="Research gaps")).to_be_visible()
            if width == 1440:
                page.get_by_label("Source claim").select_option("00000000-0000-0000-0000-000000000061")
                page.get_by_label("Independent replication across sites").check()
                page.get_by_role("button", name="Save gap hypothesis").click()
                expect(page.get_by_text("The reported limitation may remain open within these selected papers.")).to_be_visible()
                page.get_by_role("button", name="Search selected private papers for possible counterevidence").click()
                expect(page.get_by_text("Independent calibration was tested across three sites.")).to_be_visible()
                page.get_by_label("Screening note").fill("Compare the full protocols.")
                page.get_by_role("button", name="Save screening").click()
                expect(page.get_by_text("1 review events")).to_be_visible()
                page.get_by_text("Evidence dependencies").click()
                expect(page.get_by_text("reported limitation or future work")).to_be_visible()
                page.get_by_label("Review note").fill("Review external replications before acceptance.")
                page.get_by_role("button", name="needs review", exact=True).click()
                expect(page.get_by_text("Review saved.")).to_be_visible()
                page.screenshot(path=str(screenshots / "fixture-research-gaps.png"), full_page=True)
                page.get_by_role("button", name="Scientific synthesis").click()
                page.get_by_label("Field study of calibration methods").check()
                page.get_by_label("Independent replication across sites").check()
                page.get_by_role("button", name="Build and save synthesis").click()
                expect(page.get_by_role("heading", name="Saved evidence matrix")).to_be_visible()
                expect(page.get_by_text("The reported calibration result varies by site.").first).to_be_visible()
                page.get_by_label("Review note").fill("Inspect the protocols before confirming this matrix.")
                page.get_by_role("button", name="Save review").click()
                expect(page.get_by_text("Synthesis review saved.")).to_be_visible()
                page.get_by_role("button", name="Open evidence matrix").click()
                page.screenshot(path=str(screenshots / "fixture-scientific-synthesis.png"), full_page=True)
                page.get_by_role("button", name="Scientific stress tests").click()
                page.get_by_label("Stress-test claim").select_option("00000000-0000-0000-0000-000000000050")
                page.get_by_label("Independent replication across sites").check()
                page.get_by_role("button", name="Run and save stress test").click()
                expect(page.get_by_role("heading", name="Stress evidence for this claim")).to_be_visible()
                page.get_by_label("Reasoning note").fill("Inspect the independent experimental protocol.")
                page.get_by_role("button", name="Save evidence-based decision").click()
                expect(page.get_by_text("Researcher decision saved with the selected exact evidence.")).to_be_visible()
                page.screenshot(path=str(screenshots / "fixture-scientific-stress.png"), full_page=True)
                gap_records[0]["reviews"][0]["decision"] = "approve_within_scope"
                page.get_by_role("button", name="Experiment plans").click()
                page.get_by_label("Reviewed research gap").select_option(gap_records[0]["id"])
                page.get_by_role("button", name="Save versioned design").click()
                expect(page.get_by_role("heading", name="Exact source premises")).to_be_visible()
                expect(page.get_by_text("This is a proposed experiment, not an executed study.")).to_be_visible()
                with page.expect_download() as transfer:
                    page.get_by_role("button", name="Export Markdown design").click()
                exported = Path(transfer.value.path()).read_text()
                assert "Field study of calibration methods, p. 1" in exported
                assert citation_id not in exported
                page.screenshot(path=str(screenshots / "fixture-experiment-plan.png"), full_page=True)
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Research history").click()
            page.get_by_role("button", name="Open conversation").click()
            expect(page.get_by_text("Which studies reported calibration drift?")).to_be_visible()
            if width == 390:
                page.get_by_role("button", name="Open navigation").click()
            page.get_by_role("button", name="Numerical inspection").click()
            expect(page.get_by_role("heading", name="Numerical verification")).to_be_visible()
            if width == 1440:
                page.get_by_role("textbox", name="Search source passages").fill("calibration error")
                page.get_by_role("button", name="Find passages").click()
                page.get_by_label("Calculation", exact=True).select_option("convert")
                page.get_by_label("Passage", exact=True).select_option(citation_id)
                page.get_by_label("Exact written number").fill("4.2%")
                page.get_by_label("Unit", exact=True).select_option("%")
                page.get_by_label("Convert to", exact=True).select_option("fraction")
                page.get_by_role("button", name="Verify and save").click()
                expect(page.get_by_role("heading", name="Unit conversion · 0.042 fraction")).to_be_visible()
            page.screenshot(path=str(screenshots / f"fixture-numerical-{width}.png"), full_page=True)
            if width == 1440:
                page.get_by_role("button", name="Account menu").click()
                page.get_by_role("button", name="Account & workspace").click()
                expect(page.get_by_role("heading", name="Workspace settings")).to_be_visible()
                page.locator(".theme-button").click()
                page.wait_for_timeout(120)
                button_style = page.locator(".settings-panel .button.secondary").first.evaluate("el => ({ disabled: el.disabled, color: getComputedStyle(el).color, background: getComputedStyle(el).backgroundColor, opacity: getComputedStyle(el).opacity })")
                assert button_style["disabled"] is False and button_style["opacity"] == "1", button_style
                page.screenshot(path=str(screenshots / "fixture-dark-theme.png"), full_page=True)
            if width == 390:
                assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
                page.get_by_role("button", name="Open navigation").click()
                expect(page.locator("aside.sidebar")).to_be_visible()
                page.wait_for_timeout(250)
                assert page.locator("aside.sidebar").bounding_box()["x"] == 0
                page.screenshot(path=str(screenshots / "fixture-mobile-navigation.png"), full_page=True)
                page.get_by_role("button", name="Close mobile navigation").click()
            context.close()
        saved_papers = list(papers)
        papers.clear()
        empty_context = browser.new_context(viewport={"width": 1440, "height": 960})
        empty_page = empty_context.new_page()
        empty_page.route("**/api/cloud/**", api)
        empty_page.route("**/api/cloud/workspaces/**", api)
        empty_page.goto(origin + "/workspace", wait_until="networkidle")
        expect(empty_page.get_by_role("heading", name="Your library is ready for its first paper.")).to_be_visible()
        empty_page.screenshot(path=str(screenshots / "fixture-dashboard-empty.png"), full_page=True)
        empty_page.get_by_role("button", name="Paper library").click()
        expect(empty_page.get_by_role("heading", name="Your research library starts here")).to_be_visible()
        empty_page.screenshot(path=str(screenshots / "fixture-library-empty.png"), full_page=True)
        papers.extend(saved_papers)
        empty_context.close()
        recovery_page = browser.new_page(viewport={"width": 390, "height": 844})
        recovery_page.goto(origin + "/sign-in", wait_until="networkidle")
        recovery_page.get_by_role("link", name="Recover account access").click()
        expect(recovery_page).to_have_url(origin + "/account-recovery")
        expect(recovery_page.get_by_role("heading", name="Recover account access")).to_be_visible()
        expect(recovery_page.get_by_text("Use the same Google account you used before.", exact=False)).to_be_visible()
        recovery_page.screenshot(path=str(screenshots / "fixture-account-recovery-mobile.png"), full_page=True)
        recovery_page.close()
        browser.close()
    server.shutdown()
    if browser_errors:
        raise AssertionError("Browser exceptions: " + "; ".join(browser_errors))
    print(f"React cloud UI synthetic API fixture passed at desktop, tablet and mobile. Screenshots: {screenshots}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("screenshots", type=Path)
    run(parser.parse_args().screenshots)
