"""Acceptance for the hosted portfolio profile with disposable synthetic data."""

from fastapi.testclient import TestClient

from navigator.render_demo import create_demo

HOST = "portfolio.onrender.com"
ORIGIN = f"https://{HOST}"


def test_public_demo_is_read_only_and_recovers_after_cold_start(monkeypatch):
    for key in ("RPN_DATABASE_PATH", "RPN_AUTH_ROOT", "RPN_OCR_LANGUAGE", "RPN_RESEARCH_MODEL",
                "RPN_EMBEDDING_MODEL", "RPN_DISCOVERY_ENABLED"):
        monkeypatch.setenv(key, "unused-local-configuration")

    original_sources = None
    for _ in range(2):
        with TestClient(create_demo(HOST), base_url=ORIGIN) as client:
            assert client.get("/").status_code == 200
            assert "Read-only sample workspace" in client.get("/").text
            assert client.get("/assets/demo.js").status_code == 200
            assert client.get("/healthz").json() == {"status": "ok"}
            assert client.get("/readyz").json() == {"status": "ready"}
            assert client.get("/", headers={"Host": "wrong.example"}).status_code == 400
            assert client.get("/").headers["strict-transport-security"] == "max-age=31536000"
            for path in ("/w/private/", "/api/account/session", "/api/discovery/status", "/api/research/status",
                         "/api/papers", "/openapi.json"):
                assert client.get(path).status_code == 404
            for path in ("/api/papers", "/api/ingestion/jobs", "/api/discovery/import", "/api/research/answers",
                         "/demo/sample"):
                assert client.post(path).status_code in (404, 405)
                assert client.post(path, content=b"A" * (64 * 1024)).status_code == 413

            sample = client.get("/demo/sample").json()
            assert len(sample["papers"]) == len(sample["graph"]["claims"]) == 2
            assert sample["comparison"]["result"]["relationship"] == "numerical_disagreement"
            assert sample["gap"]["hypothesis"]["basis"] == "limitation"
            assert len(sample["assessment"][0]["items"]) == 25
            assert sample["calculation"]["result"]["value"] == "0.20"
            assert sample["stress"]["id"] and sample["plan"]["id"]
            assert sample["review"]["flow"]["included"] == 2
            assert sample["workflow"]["status"] == "completed"
            assert client.get("/demo/search", params={"q": "qzxqzxqzx"}).json() == []
            assert client.get("/demo/search", params={"q": "x" * 161}).status_code == 422
            hits = client.get("/demo/search", params={"q": "optical drift"}).json()
            assert 1 <= len(hits) <= 6
            for citation in sample["report"]["citations"]:
                path = f"/demo/evidence/{citation['id']}"
                source = client.get(path).json()
                assert (source["quote"], source["page"], source["bbox"]) == (
                    citation["quote"], citation["page"], citation["bbox"])
                assert client.get(path + "/page.png").content.startswith(b"\x89PNG\r\n\x1a\n")
            assert client.get("/demo/evidence/unknown").status_code == 404
            for kind in ("md", "html", "json", "csv", "bib", "ris"):
                export = client.get("/demo/report/" + kind)
                assert export.status_code == 200
                assert f'synthetic-evidence-brief.{kind}"' in export.headers["content-disposition"]
            if original_sources is None:
                original_sources = sample["sources"]
            else:
                assert sample["sources"] == original_sources


def test_invite_only_demo_reuses_secure_workspace_auth(tmp_path):
    password = "an original disposable demo fixture phrase"
    with TestClient(create_demo(HOST, password, tmp_path / "auth"), base_url=ORIGIN) as client:
        assert client.get("/demo/sample").status_code == 404
        assert client.get("/w/private/demo/sample").status_code == 401
        login = {"username": "recruiter", "password": password}
        assert client.post("/api/account/login", json=login).status_code == 403
        response = client.post("/api/account/login", json=login, headers={"Origin": ORIGIN})
        assert response.status_code == 204
        cookie = response.headers["set-cookie"].lower()
        assert all(flag in cookie for flag in ("secure", "httponly", "samesite=strict"))
        session = client.get("/api/account/session").json()
        workspace, = session["workspaces"]
        path = f"/w/{workspace['id']}"
        assert client.get(path + "/demo/sample").status_code == 200
        assert client.get(path + "/api/research/status").status_code == 404
        assert client.get("/w/00000000000000000000000000000000/demo/sample").status_code == 404
        assert client.post(path + "/api/papers", headers={"Origin": ORIGIN, "X-RPN-CSRF": session["csrf"]},
                           content=b"rejected upload").status_code == 413
        assert client.get(path + "/demo/sample", headers={"Host": "wrong.example"}).status_code == 400
        assert client.get("http://" + HOST + path + "/demo/sample").status_code == 403
