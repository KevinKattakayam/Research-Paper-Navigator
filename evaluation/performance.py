"""Measure bounded local HTTP workloads using generated PDFs."""

import argparse
import json
import os
import platform
import resource
import sqlite3
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

from fastapi.testclient import TestClient

from evaluation.run import fixture_pdf
from navigator.api import create_app
from navigator.store import Corpus


def measure(path, paper_count):
    samples = {}

    def timed(name, operation):
        start = perf_counter()
        result = operation()
        samples.setdefault(name, []).append(round((perf_counter() - start) * 1000, 3))
        return result

    def checked(response):
        if not response.is_success:
            raise RuntimeError(f"The fixture returned HTTP {response.status_code}.")
        return response

    generated = [(f"fixture-{index}.pdf", fixture_pdf(
        f"Calibration benchmark series {index} measured {index + 20} optical samples."
    )) for index in range(paper_count)]
    client = TestClient(create_app(path), base_url="http://localhost")
    timed("cold_testclient_startup", client.__enter__)
    empty_size = path.stat().st_size
    try:
        papers = []
        for offset in range(0, len(generated), 4):
            files = [("files", (name, data, "application/pdf")) for name, data in generated[offset:offset + 4]]
            result = timed("upload_and_index_batch", lambda: checked(client.post("/api/papers", files=files)).json())
            papers.extend(row["paper"]["id"] for row in result if row["status"] == "imported")
        if len(papers) != paper_count:
            raise RuntimeError("Fixture corpus was not fully indexed.")
        scope = {"paper_ids": papers[:2]}
        for _ in range(12):
            timed("list_papers", lambda: checked(client.get("/api/papers?limit=12")))
            search = timed("keyword_search", lambda: checked(client.post("/api/evidence/search", json={
                "query": "calibration optical", "paper_ids": scope["paper_ids"],
            })).json())
        passage = search["matches"][0]
        for _ in range(3):
            timed("citation_png", lambda: checked(client.get(f"/api/evidence/{passage['id']}/page.png")))
            timed("claim_graph_lookup", lambda: checked(client.post("/api/research/graph", json=scope)))
        workflow = timed("workflow_draft", lambda: checked(client.post("/api/workflows", json=scope | {
            "template": "comparison", "objective": "Compare optical calibration benchmarks",
        })).json())
        workflow_path = "/api/workflows/" + workflow["id"]

        def execute_workflow():
            checked(client.post(workflow_path + "/start", json=scope))
            end = perf_counter() + 10
            while perf_counter() < end:
                response = checked(client.post(workflow_path + "/inspect", json=scope)).json()
                if response["status"] == "completed":
                    return
                if response["status"] not in {"queued", "running"}:
                    break
                sleep(0.02)
            raise RuntimeError("The performance fixture workflow did not complete.")

        timed("workflow_comparison_until_observed", execute_workflow)
        report = timed("compose_report", lambda: checked(client.post("/api/reports", json=scope | {
            "template": "workflow", "title": "Calibrated sample comparison", "objective": "Inspect comparative evidence",
            "artifacts": [{"kind": "workflow", "id": workflow["id"]}],
        })).json())
        for _ in range(4):
            timed("report_export_markdown", lambda: checked(
                client.post(f"/api/reports/{report['id']}/export/md", json=scope)))
            timed("dependency_walk", lambda: checked(client.post("/api/research/impact", json=scope | {
                "kind": "report", "native_id": report["id"], "direction": "upstream",
            })))
        review = timed("review_protocol_create", lambda: checked(client.post("/api/research/literature", json={
            "title": "Optical calibration fixture", "objectives": "Compare instruments",
            "questions": ["What methods were used?"], "inclusion": ["Reports optical measurements"],
            "exclusion": ["No measurements"],
        })).json())
        timed("review_attach_and_count", lambda: checked(client.post(
            f"/api/research/literature/{review['review_id']}/papers", json=scope | {"protocol_id": review["id"]})))
        size_before_delete = path.stat().st_size
        timed("delete_paper_and_apply_dependencies", lambda: checked(client.delete(f"/api/papers/{papers[0]}")))
        with Corpus(path).connect() as db:
            count = db.execute("SELECT count(*) FROM papers").fetchone()[0]
            if count != paper_count - 1 or db.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Performance fixture deletion or integrity check failed.")
    finally:
        client.__exit__(None, None, None)
    warm = TestClient(create_app(path), base_url="http://localhost")
    timed("warm_testclient_startup", warm.__enter__)
    try:
        checked(warm.get("/readyz"))
    finally:
        warm.__exit__(None, None, None)
    return {
        "kind": "synthetic HTTP TestClient measurements",
        "environment": {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
                        "os": platform.system(), "machine": platform.machine(), "logical_cpus": os.cpu_count()},
        "papers": paper_count, "fixture_pdf_bytes": sum(len(pdf) for _, pdf in generated),
        "db_size_empty_bytes": empty_size, "db_size_indexed_bytes": size_before_delete,
        "db_size_after_delete_bytes": path.stat().st_size,
        "peak_process_rss_kib_linux": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "peak_child_rss_kib_linux": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        "measurements_ms": {name: {"samples": values, "median": round(median(values), 3)}
                            for name, values in samples.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--papers", type=int, default=12)
    args = parser.parse_args()
    if not 2 <= args.papers <= 32:
        parser.error("Choose 2 to 32 generated papers.")
    forbidden = ("RPN_OCR_LANGUAGE", "RPN_EMBEDDING_MODEL", "RPN_RESEARCH_MODEL", "RPN_DISCOVERY_ENABLED")
    if any(os.environ.get(name) for name in forbidden):
        parser.error("Unset provider and OCR configuration before measuring offline workloads.")
    with TemporaryDirectory(prefix="rpn-perf-") as work:
        print(json.dumps(measure(Path(work) / "bench.sqlite3", args.papers), indent=2))


if __name__ == "__main__":
    main()
