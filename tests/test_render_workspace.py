"""Verify that the hosted workspace uses real tools with bounded, isolated sessions."""

from pathlib import Path
from time import monotonic, sleep

from fastapi.testclient import TestClient

from navigator.demo_seed import build_workspace_snapshot
from navigator.render_workspace import COOKIE, create_render_workspace

ORIGIN = "https://portfolio.onrender.com"


def start(client):
    response = client.post("/api/demo/session", headers={"Origin": ORIGIN})
    assert response.status_code == 201
    cookie = response.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("secure", "httponly", "samesite=strict"))
    return response.json()["url"].rstrip("/"), client.get("/api/account/session").json()["csrf"]


def test_hosted_research_tools_and_isolation(tmp_path: Path):
    snapshot = tmp_path / "snapshot"
    build_workspace_snapshot(snapshot)
    with TestClient(create_render_workspace(snapshot, ORIGIN), base_url=ORIGIN) as app:
        assert app.get("/readyz").json() == {"status": "ready"}
        assert app.post("/api/demo/session").status_code == 403
        assert app.get("/w/" + "a" * 32 + "/api/papers").status_code == 401
        prefix, csrf = start(app)
        first_cookie = app.cookies[COOKIE]
        assert "data-hosted-workspace" in app.get(prefix + "/").text
        papers = app.get(prefix + "/api/papers").json()
        assert len(papers) == 6
        selected = [paper["id"] for paper in papers if paper["title"].startswith("Urban cooling")]
        assert len(selected) == 2
        scope = {"paper_ids": selected}
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": csrf}

        def post(path, body, code=200):
            response = app.post(prefix + path, headers=headers, json=body)
            assert response.status_code == code, response.text
            return response.json()

        assert app.post(prefix + "/api/papers", headers=headers, files={"files": ("bad.pdf", b"test")}).status_code == 415
        assert app.delete(prefix + "/api/papers/" + selected[0], headers=headers).status_code == 404
        assert app.post(prefix + "/api/evidence/search", headers={"Origin": ORIGIN}, json={"query": "shade"}).status_code == 403
        hits = post("/api/evidence/search", scope | {"query": "shade pavement"})["matches"]
        match = next(hit for hit in hits if "pavement temperature" in hit["quote"])
        assert app.get(prefix + f"/api/evidence/{match['id']}/page.png").content.startswith(b"\x89PNG")
        structure = app.get(prefix + f"/api/papers/{selected[0]}/structure").json()
        assert structure
        assert app.get(prefix + f"/api/papers/{selected[0]}/tables/1/page.png").status_code == 200
        graph = post("/api/research/graph", scope)
        assert len(graph["claims"]) == 2
        gap = post("/api/research/gaps", scope)[0]
        challenge = post(f"/api/research/gaps/{gap['id']}/sample-challenge", scope, 201)
        candidate = challenge["counterexamples"][0]
        source = candidate["discovery_record"]["primary"]["sample_evidence"]
        result = post(f"/api/research/gaps/{gap['id']}/counterexamples/{candidate['id']}/reviews",
                      scope | {"verdict": "partial_counterexample", "note": "Reviewed the candidate sample.",
                               "passage_id": source["id"]}, 201)
        assert result["revision"] == "weakened_by_counterexamples"
        workflow = post("/api/workflows", scope | {"template": "explore", "objective": "Compare shade and pavement"}, 201)
        post(f"/api/workflows/{workflow['id']}/start", scope)
        deadline = monotonic() + 4
        while monotonic() < deadline:
            completed = post(f"/api/workflows/{workflow['id']}/inspect", scope)
            if completed["status"] == "completed":
                break
            sleep(0.04)
        assert completed["status"] == "completed"
        report = post("/api/reports", scope | {"template": "combined", "title": "My isolated report",
                                               "objective": "Review the sample papers.", "citations": [match["id"]]}, 201)
        assert report["citations"][0]["quote"] == match["quote"]
        assert post(f"/api/reports/{report['id']}/export/json", scope)["title"] == "My isolated report"

        app.cookies.clear()
        second, second_csrf = start(app)
        assert second != prefix
        assert app.get(prefix + "/api/papers").status_code == 404
        isolated = app.post(second + "/api/reports/history", json=scope,
                            headers={"Origin": ORIGIN, "X-RPN-CSRF": second_csrf}).json()
        assert not isolated
        app.cookies.clear()
        app.cookies.set(COOKIE, first_cookie)
        assert post(f"/api/reports/{report['id']}/export/json", scope)["title"] == "My isolated report"
        assert app.post("/api/account/logout", headers=headers, json={}).status_code == 204
        assert app.get(prefix + "/api/papers").status_code == 401
