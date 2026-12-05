"""Offline, exact-source experiment design and authenticated persistence checks."""

from uuid import UUID

from fastapi.testclient import TestClient

from navigator.cloud_experiment import CloudPlanCreate, build_cloud_plan
from navigator.cloud_web import create_cloud_app
from navigator.cloud_workspaces import ResearchPaper, SearchCitation
from tests.test_cloud_web import Auth, ORIGIN, Pdfs, WORKSPACE, Workspaces, sign_in


def fixture():
    paper = "a" * 64
    source = SearchCitation(id=f"{paper}.1.1", paper_id=paper, page=1,
        bbox=(40, 100, 500, 140), section="Limitations", kind="text",
        quote="Our study is limited to one benchmark dataset and does not evaluate diverse settings.",
        provenance="server_verified", document_id=UUID(int=1))
    gap = {"id": str(UUID(int=70)), "claim_id": str(UUID(int=71)), "citation_id": source.id,
           "scope": [paper], "proposal": {"research_question": "Does the method generalize across datasets?",
               "hypothesis": "The reported limitation may remain open within these selected papers."},
           "reviews": [{"decision": "approve_within_scope", "created_at": "2026-12-06T10:00:00Z"}]}
    return paper, source, gap


def test_plan_uses_original_checklist_and_marks_suggestions_unverified():
    paper, source, gap = fixture()
    data = CloudPlanCreate(paper_ids=[paper], gap_id=UUID(gap["id"]))
    plan = build_cloud_plan(data, gap, None, [source])
    assert plan["premises"][0]["id"] == source.id
    assert plan["premises"][0]["bbox"] == source.bbox
    assert plan["fields"]["question"]["kind"] == "evidence_derived_suggestion"
    assert any(item["field"] == "method" and item["state"] == "missing" for item in plan["checklist"])
    assert all(item["kind"] == "unverified_design_suggestion" for item in plan["suggestions"])
    revision = build_cloud_plan(CloudPlanCreate(paper_ids=[paper], previous_id=UUID(int=80),
        fields={"method": "Compare held-out datasets under the same protocol."}), gap,
        {"snapshot": plan}, [source])
    assert revision["fields"]["method"]["kind"] == "researcher_authored"
    assert revision["source_ids"] == plan["source_ids"]


def test_reviewed_gap_plan_api_is_owner_scoped_and_requires_exact_source():
    paper, source, gap = fixture()
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda actor, workspace: [ResearchPaper(
        id=paper, title="Fixture study", authors=None, filename="fixture.pdf", doi=None,
        document_id=UUID(int=1), page_count=1, provenance="server_verified",
        created_at="2026-12-06T10:00:00Z")] if actor == "owner-token" and workspace == WORKSPACE else []
    workspaces.citation = lambda actor, workspace, identity: (
        source if actor == "owner-token" and workspace == WORKSPACE and identity == source.id else None)
    stored = []

    def records(actor, workspace, operation, options):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "list_gaps":
            return [gap]
        if operation == "list_plans":
            return stored
        if operation == "save_plan":
            assert options["source_ids"] == [source.id]
            stored.append({"id": str(UUID(int=80)), "snapshot": options["snapshot"],
                           "reviews": [], "stale": False})
            return {"id": str(UUID(int=80))}
        if operation == "get_plan":
            return stored[0] if stored else None
        if operation == "review_plan":
            stored[0]["reviews"].append(options)
            return True

    pdfs.scientific_records = records
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
        research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True)
    route = f"/api/cloud/workspaces/{WORKSPACE}/experiment-plans"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        result = client.post(route, headers=headers, json={"paper_ids": [paper], "gap_id": gap["id"]})
        assert result.status_code == 201, result.text
        assert result.json()["snapshot"]["premises"][0]["quote"] == source.quote
        assert client.get(route + "/" + str(UUID(int=80))).status_code == 200
        assert client.post(route + "/" + str(UUID(int=80)) + "/reviews", headers=headers,
            json={"decision": "changes_requested", "note": "Specify metrics."}).status_code == 204
        sign_in(client, "b@example.test")
        assert client.get(route).status_code == 404
        assert client.get(route + "/" + str(UUID(int=80))).status_code == 404
