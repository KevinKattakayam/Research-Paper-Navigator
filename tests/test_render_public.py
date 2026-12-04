from fastapi.testclient import TestClient

from navigator.render_public import create_public_app


def test_public_site_exposes_same_origin_account_pages_and_no_guest():
    app = create_public_app("research.example")
    with TestClient(app, base_url="https://research.example") as client:
        landing = client.get("/")
        assert 'href="/create-account">Get Started for Free' in landing.text
        assert 'href="/sign-in">Sign In' in landing.text
        assert "Explore Features" in landing.text
        assert "/guest/" not in landing.text and "Staging" not in landing.text
        assert "frame-ancestors 'none'" in landing.headers["content-security-policy"]
        assert client.get("/readyz").json() == {"status": "ready"}
        assert client.get("/api/cloud/workspaces").status_code == 404
        assert client.post("/api/cloud/oauth/start", json={"provider": "google"}).status_code == 405
        assert client.get("/guest/").status_code == 404
        assert client.get("/guest/demo/sample").status_code == 404
        assert client.get("/", headers={"Host": "untrusted.example"}).status_code == 400
        workspace = client.get("/workspace?next=https://untrusted.example", follow_redirects=False)
        assert workspace.status_code == 303 and workspace.headers["location"] == "/sign-in"
        assert "<h1 id=\"account-title\">Create Account</h1>" in client.get("/create-account").text
        assert "<h1 id=\"account-title\">Sign In</h1>" in client.get("/sign-in").text
