from uuid import UUID

from navigator.cloud_synthesis import build_cloud_synthesis
from navigator.cloud_scientific_records import scientific_evidence_dependencies
from navigator.cloud_workspaces import ResearchPaper, SearchCitation


def test_matrix_retains_exact_cross_paper_sources_and_uncertainty():
    paper_ids = ["a" * 64, "b" * 64]
    papers = [ResearchPaper(id=identity, title=f"Study {index}", authors=None,
                            filename=f"study-{index}.pdf", doi=None, document_id=UUID(int=index),
                            page_count=2, provenance="server_verified", created_at="2026-12-05T08:00:00Z")
              for index, identity in enumerate(paper_ids, 1)]
    quotes = ["Our results show that the cache method reduced latency by 12 percent on the benchmark dataset.",
              "Our results show that the cache method increased latency by 8 percent on a different dataset."]
    sources = [SearchCitation(id=f"{paper}.1.1", paper_id=paper, page=1,
                              bbox=(40, 100, 500, 140), section="Results", kind="text",
                              quote=quote, provenance="server_verified", document_id=UUID(int=index))
               for index, (paper, quote) in enumerate(zip(paper_ids, quotes, strict=True), 1)]
    graph = {"claims": [{"id": str(UUID(int=index)), "paper_id": source.paper_id,
                         "citation_id": source.id, "statement": source.quote,
                         "context": {"dataset": "dataset", "method": "cache method",
                                     "metric": "latency", "numerical_result": "12 percent" if index == 1 else "8 percent"},
                         "reviews": []} for index, source in enumerate(sources, 1)], "edges": []}
    result = build_cloud_synthesis(papers, dict(zip(paper_ids, ([row] for row in sources), strict=True)),
                                   graph, ["datasets", "methods", "results", "claims"])
    assert result["version"] == "evidence-matrix-v1"
    assert result["source_ids"] == sorted(row.id for row in sources)
    assert all(cell["entries"] for row in result["rows"] for cell in row["cells"])
    assert result["comparisons"]
    assert result["comparisons"][0]["result"]["relationship"] != "direct_contradiction"
    assert "do not prove absence" in result["interpretation"]


def test_dependency_graph_links_saved_comparison_and_synthesis_to_exact_sources():
    cited = "a" * 64 + ".1.1"
    graph = scientific_evidence_dependencies([], [], [{"id": str(UUID(int=1))}],
        [{"id": str(UUID(int=2)), "left_id": str(UUID(int=1)), "right_id": str(UUID(int=3)),
          "left_citation_id": cited, "right_citation_id": "b" * 64 + ".1.1", "reviews": []}],
        [{"id": str(UUID(int=4)), "scope": ["a" * 64, "b" * 64],
          "source_ids": [cited], "reviews": []}], plans=[
          {"id": str(UUID(int=5)), "gap_id": None, "previous_id": None,
           "source_ids": [cited], "stale": False, "reviews": []}])
    assert graph["version"] == "scientific-dependency-v1"
    assert {edge["role"] for edge in graph["edges"]} >= {
        "left_evidence", "exact_matrix_evidence", "selected_paper", "exact_plan_premise"}
    assert any(node["citation_id"] == cited for node in graph["nodes"] if node["kind"] == "passage")
