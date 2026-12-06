"""Offline literature protocol, source-bound extraction and workspace route checks."""

from uuid import UUID

from fastapi.testclient import TestClient

from navigator.cloud_literature import CloudReviewCreate, review_progress, review_synthesis, suspected_duplicates
from navigator.cloud_web import create_cloud_app
from navigator.cloud_workspaces import ResearchPaper, SearchCitation
from tests.test_cloud_web import Auth, ORIGIN, Pdfs, WORKSPACE, Workspaces, sign_in


def _protocol():
    return {"title": "Controlled thermal baselines", "objectives": "Compare selected controlled trials.",
            "questions": ["Do the reported baselines agree?"],
            "inclusion": ["Controlled thermal trial"], "exclusion": ["No reported baseline"],
            "extraction_fields": ["Methodology"]}


def test_protocol_validation_duplicate_hint_and_cited_synthesis():
    paper = "a" * 64
    model = CloudReviewCreate.model_validate({"protocol": _protocol(), "paper_ids": [paper]})
    assert model.protocol.final_stage == "full_text"
    papers = [ResearchPaper(id=id_, title="Trial", authors=None, filename=f"{index}.pdf",
        doi="10.1234/thermal", document_id=UUID(int=index), page_count=1,
        provenance="server_verified", created_at="2026-12-06T12:00:00Z")
        for index, id_ in enumerate((paper, "b" * 64), 1)]
    assert suspected_duplicates(papers)[papers[1].id] == paper
    review = {"revision": 1, "protocol": model.protocol.model_dump(),
        "papers": [{"id": paper, "title": "Trial"}],
        "screenings": [{"paper_id": paper, "decision": "included", "citation_id": paper + ".1.1"}],
        "extractions": [{"paper_id": paper, "field": "Methodology", "state": "reported",
                         "citation_id": paper + ".1.1", "quote": "Exact method", "quality": "moderate"}]}
    assert review_progress(review)["included"] == 1
    review["screenings"].append({"paper_id": paper, "decision": "excluded", "citation_id": None})
    assert review_progress(review)["included"] == 1
    snapshot = review_synthesis(review)
    assert snapshot["citation_ids"] == [paper + ".1.1"]
    assert "not an exhaustive" in snapshot["limitations"][0]


def test_review_routes_require_owner_and_exact_extraction_quote():
    paper = "a" * 64
    source = SearchCitation(id=paper + ".1.1", paper_id=paper, page=1,
        bbox=(10, 30, 200, 55), section="Methods", kind="text",
        quote="The controlled trial used a fixed thermal protocol.",
        provenance="server_verified", document_id=UUID(int=1))
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda actor, workspace: [ResearchPaper(
        id=paper, title="Thermal trial", authors=None, filename="trial.pdf", doi=None,
        document_id=UUID(int=1), page_count=1, provenance="server_verified",
        created_at="2026-12-06T12:00:00Z")] if actor == "owner-token" and workspace == WORKSPACE else []
    workspaces.citation = lambda actor, workspace, identity: (
        source if actor == "owner-token" and workspace == WORKSPACE and identity == source.id else None)
    workspaces.reporting_sources = lambda actor, workspace, identity: (
        [source] if actor == "owner-token" and workspace == WORKSPACE and identity == paper else [])
    review_id = str(UUID(int=91))
    saved = {"id": review_id, "revision": 1, "protocol": _protocol(),
             "papers": [{"id": paper, "title": "Thermal trial", "doi": None, "filename": "trial.pdf"}],
             "screenings": [], "extractions": [], "syntheses": []}
    created = []

    def records(actor, workspace, operation, options):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "list_reviews":
            return [{"id": review_id, "title": saved["protocol"]["title"]}] if created else []
        if operation == "create_review":
            created.append(True)
            return {"id": review_id}
        if operation == "get_review":
            return saved if created else None
        if operation == "screen_paper":
            saved["screenings"].insert(0, options)
            return True
        if operation == "extract_paper":
            saved["extractions"].insert(0, options)
            return True
        if operation == "save_review_synthesis":
            assert options["source_ids"] == [source.id]
            saved["syntheses"].insert(0, {"id": str(UUID(int=92)), "snapshot": options["snapshot"]})
            return {"id": str(UUID(int=92))}

    pdfs.scientific_records = records
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
        research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True)
    base = f"/api/cloud/workspaces/{WORKSPACE}/literature-reviews"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        result = client.post(base, headers=headers, json={"protocol": _protocol(), "paper_ids": [paper]})
        assert result.status_code == 201, result.text
        assert client.get(base + "/" + review_id).json()["progress"]["awaiting_screening"] == 1
        assert client.get(base + "/" + review_id + "/papers/" + paper + "/sources").json()[0]["id"] == source.id
        screen = {"paper_id": paper, "stage": "full_text", "decision": "included", "reason": "Exact study text.",
                  "citation_id": source.id}
        assert client.post(base + "/" + review_id + "/screenings", headers=headers, json=screen).status_code == 204
        extract = {"paper_id": paper, "field": "Methodology", "state": "reported", "citation_id": source.id,
                   "quote": "fixed thermal protocol", "quality": "moderate", "quality_note": "One study."}
        assert client.post(base + "/" + review_id + "/extractions", headers=headers,
            json=extract | {"quote": "invented method"}).status_code == 404
        assert client.post(base + "/" + review_id + "/extractions", headers=headers, json=extract).status_code == 204
        synthesis = client.post(base + "/" + review_id + "/syntheses", headers=headers, json={})
        assert synthesis.status_code == 201, synthesis.text
        assert synthesis.json()["snapshot"]["reported_extractions"][0]["citation_id"] == source.id
        sign_in(client, "b@example.test")
        assert client.get(base).status_code == 404
        assert client.get(base + "/" + review_id).status_code == 404
