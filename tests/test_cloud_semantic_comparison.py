"""Bounded, offline semantic comparison contract and workspace isolation."""

from types import SimpleNamespace
from uuid import UUID

from fastapi.testclient import TestClient

from navigator.cloud_web import create_cloud_app
from navigator.cloud_workspaces import SearchCitation
from tests.test_cloud_web import Auth, ORIGIN, Pdfs, WORKSPACE, Workspaces, sign_in


def test_two_source_semantic_assessment_requires_consent_and_persists_review():
    paper_ids = ["a" * 64, "b" * 64]
    claim_ids = [str(UUID(int=61)), str(UUID(int=62))]
    sources = [SearchCitation(id=f"{paper}.1.1", paper_id=paper, page=1,
        bbox=(20, 40, 200, 75), section="Results", kind="text",
        quote=f"The independent study {index} reports a measured benchmark result.",
        provenance="server_verified", document_id=UUID(int=index))
        for index, paper in enumerate(paper_ids, 1)]
    nodes = [{"id": claim_ids[index], "citation_id": source.id,
              "statement": source.quote, "context": {}, "reviews": []}
             for index, source in enumerate(sources)]
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.citation = lambda actor, workspace, identity: (
        next((row for row in sources if row.id == identity), None)
        if actor == "owner-token" and workspace == WORKSPACE else None)
    pdfs.claim_graph = lambda actor, workspace, operation, options: (
        {"claims": nodes, "edges": []} if actor.user == "owner-token" and
        workspace == WORKSPACE and operation == "list" else None)
    saved, calls = [], []
    cited = [row.id for row in sources]

    def records(actor, workspace, operation, options):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "list_semantic":
            return saved
        if operation == "save_semantic":
            assert options["citation_ids"] == [row.id for row in sources]
            assert options["deterministic"]["verification_status"] == "citation_validated"
            record = options | {"id": str(UUID(int=63)), "reviews": []}
            saved.append(record)
            return {"id": record["id"]}
        if operation == "review_semantic":
            saved[0]["reviews"].append(options)
            return True

    def answer(actor, workspace, question, evidence, *, consent):
        calls.append((actor.user, workspace, consent, question))
        assert [row.id for row in evidence] == [row.id for row in sources]
        return {"answer": "The two reports use different settings; contradiction is unverified.",
                "citations": list(cited)}

    pdfs.scientific_records = records
    provider = SimpleNamespace(model="openai/gpt-oss-120b", answer=answer)
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
        research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True,
        research_provider=provider, research_provider_name="groq")
    route = f"/api/cloud/workspaces/{WORKSPACE}/semantic-comparisons"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        request = {"source_id": claim_ids[0], "target_id": claim_ids[1],
                   "allow_external": False, "external_provider": "groq"}
        assert client.post(route, json=request, headers=headers).status_code == 403
        assert not calls
        request["allow_external"] = True
        result = client.post(route, json=request, headers=headers)
        assert result.status_code == 201, result.text
        assert len(calls) == 1 and calls[0][2] is True
        assert client.get(route).json()[0]["citation_ids"] == [row.id for row in sources]
        review = client.post(route + "/" + str(UUID(int=63)) + "/reviews", headers=headers,
            json={"decision": "needs_review", "note": "Check protocol compatibility."})
        assert review.status_code == 204
        cited.pop()
        assert client.post(route, json=request, headers=headers).status_code == 422
        assert len(saved) == 1
        sign_in(client, "b@example.test")
        assert client.get(route).status_code == 404
