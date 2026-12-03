import io
import json
import socket
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.discovery import PaperRecord, SearchFilters, merge, normalize_doi, Arxiv
from navigator.discovery_http import DiscoveryError, DiscoveryHTTP, public_addresses
from navigator.store import Corpus, fingerprint
from test_workspace import paper_bytes

DOI = "10.5555/fixture-paper"
ARXIV = "2603.12345v2"
TITLE = "Corpus study of optical trees"


def crossref_record():
    return {"DOI": DOI.upper(), "title": [TITLE], "author": [{"given": "Ada", "family": "Morgan"}],
            "published": {"date-parts": [[2026, 3, 1]]}, "container-title": ["Fixture Journal"],
            "abstract": "<jats:p>Optical trees abstract.</jats:p>", "reference": [{"DOI": "10.5555/earlier"}],
            "update-to": [{"type": "correction"}], "is-referenced-by-count": 5,
            "link": [{"URL": "http://127.0.0.1/private", "content-type": "application/pdf"}]}


def atom():
    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom"
          xmlns:o="http://a9.com/-/spec/opensearch/1.1/">
      <o:totalResults>1</o:totalResults>
      <entry><id>https://arxiv.org/abs/{ARXIV}</id><title>{TITLE}</title>
        <arxiv:doi>{DOI}</arxiv:doi><summary>Original preprint abstract.</summary>
        <published>2026-03-01T00:00:00Z</published><author><name>Ada Morgan</name></author>
        <category term="cs.AI"/><link title="pdf" href="http://127.0.0.1/private"/>
      </entry>
    </feed>""".encode()


def submit(client, **fields):
    return client.post("/api/discovery/search", json={"query": "optical trees", "allow_external": True, **fields})


class SampleTransport:
    def __init__(self, invalid_pdf=False):
        self.calls = []
        self.invalid_pdf = invalid_pdf

    def __call__(self, provider, path):
        self.calls.append((provider, path))
        if provider == "crossref":
            if path.startswith("/works?"):
                message = {"items": [crossref_record(), {"unknown": "invalid"}], "total-results": 20}
            else:
                assert path.startswith("/works/10.5555%2Ffixture-paper")
                message = crossref_record()
            return json.dumps({"message": message}).encode()
        if provider == "arxiv":
            return atom()
        assert (provider, path) == ("arxiv_pdf", f"/pdf/{ARXIV}")
        return b"<html>blocked</html>" if self.invalid_pdf else paper_bytes()


def test_search_merges_doi_and_preserves_provider_scope_history_and_cache(tmp_path):
    adapter = SampleTransport()
    with TestClient(create_app(tmp_path / "search.sqlite3", discovery_transport=adapter),
                    base_url="http://localhost") as client:
        assert client.get("/api/discovery/status").json()["enabled"]
        denied = submit(client, allow_external=False)
        assert denied.status_code == 422 and not adapter.calls
        result = submit(client, author="Morgan", from_year=2024, to_year=2026).json()
        merged, = result["records"]
        assert merged["primary"]["pdf_id"] == ARXIV
        assert merged["primary"]["doi"] == DOI
        crossref, arxiv = merged["sources"]
        assert crossref["reference_dois"] == ["10.5555/earlier"]
        assert crossref["editorial_status"] == "correction_notice"
        assert crossref["abstract"] == "Optical trees abstract."
        assert crossref["open_access"] == "unknown"
        assert arxiv["access"] == "public_preprint_pdf"
        assert "127.0.0.1" not in json.dumps(result)
        assert result["has_more"]
        crossref_query = parse_qs(urlsplit(adapter.calls[0][1]).query)
        assert crossref_query["filter"] == ["from-pub-date:2024-01-01,until-pub-date:2026-12-31"]
        assert crossref_query["query.author"] == ["Morgan"]
        again = submit(client, author="Morgan", from_year=2024, to_year=2026).json()
        assert all(provider["cached"] for provider in again["providers"])
        assert len(adapter.calls) == 2
        resolved = client.post("/api/discovery/doi", json={"doi": f"https://doi.org/{DOI.upper()}", "allow_external": True})
        assert resolved.status_code == 200
        assert resolved.json()["records"][0]["primary"]["doi"] == DOI
        assert client.post(f"/api/discovery/history/{result['history_id']}/save", json={"name": "Optical strategy"}).status_code == 200
        saved, = client.get("/api/discovery/history?saved=true").json()
        assert saved["strategy"] == "Optical strategy" and saved["filters"]["author"] == "Morgan"
        assert client.get(f"/api/discovery/history/{result['history_id']}").json()["results"]["records"] == result["records"]


def test_authorized_fixed_origin_pdf_import_uses_ingestion_and_deduplicates(tmp_path):
    path = tmp_path / "search.sqlite3"
    adapter = SampleTransport()
    with TestClient(create_app(path, discovery_transport=adapter), base_url="http://localhost") as client:
        payload = {"arxiv_id": ARXIV, "confirm_authorized_download": True}
        assert client.post("/api/discovery/import", json=payload).status_code == 404
        assert client.post("/api/discovery/import", json=payload | {"arxiv_id": "http://127.0.0.1/pdf"}).status_code == 422
        assert not adapter.calls
        assert submit(client).status_code == 200
        queued = client.post("/api/discovery/import", json=payload)
        assert queued.status_code == 202
        job = queued.json()
        again = client.post("/api/discovery/import", json=payload).json()
        assert again["id"] == job["id"]
        for _ in range(80):
            state = client.get(f"/api/ingestion/jobs/{job['id']}").json()["status"]
            if state in {"completed", "partially_completed", "failed"}:
                break
            time.sleep(.05)
        assert state == "partially_completed"
        assert client.get("/api/papers").json()[0]["id"] == fingerprint(paper_bytes())
    with Corpus(path).connect() as db:
        assert db.execute("SELECT arxiv_id FROM discovery_imports").fetchone()[0] == ARXIV


def test_partial_results_and_invalid_pdf_preserve_service_state(tmp_path):
    good = SampleTransport(invalid_pdf=True)

    def partial(provider, path):
        if provider == "crossref":
            raise DiscoveryError("rate_limited", retry_after=55)
        return good(provider, path)

    with TestClient(create_app(tmp_path / "search.sqlite3", discovery_transport=partial),
                    base_url="http://localhost") as client:
        result = submit(client).json()
        assert result["providers"][0]["status"] == "rate_limited"
        assert result["records"][0]["primary"]["provider"] == "arxiv"
        response = client.post("/api/discovery/import", json={"arxiv_id": ARXIV, "confirm_authorized_download": True})
        assert response.status_code == 422 and response.json()["detail"] == "invalid_pdf_response"
        assert client.get("/api/ingestion/jobs").json() == []


def test_identity_filters_and_bad_atom_data():
    assert normalize_doi("https://doi.org/10.5555%2FFIXTURE-PAPER") == DOI
    assert normalize_doi("10.5555/../test") is None
    base = {"title": TITLE, "identifier": "local", "authors": ["Ada Morgan"], "publication_year": 2026,
            "open_access": "unknown", "access": "metadata_only", "landing_url": "https://doi.org/fixture"}
    first = PaperRecord(provider="crossref", **base)
    second = PaperRecord(provider="arxiv", **base)
    assert len(merge([first, second])) == 1
    assert len(merge([first, second.model_copy(update={"publication_year": 2025})])) == 2
    assert len(merge([first.model_copy(update={"doi": DOI}),
                      second.model_copy(update={"doi": "10.5555/other"})])) == 2
    with pytest.raises(DiscoveryError, match="malformed_provider_response"):
        Arxiv(lambda *_: b'<!DOCTYPE foo [<!ENTITY bad "x">]><foo/>').search(SearchFilters(query="trees"))


def test_safe_transport_rejects_private_addresses_redirects_size_and_honors_retry(monkeypatch):
    def local(*_args, **_kwargs):
        return [(socket.AF_INET6, 0, 0, "", ("::ffff:127.0.0.1", 443, 0, 0))]
    monkeypatch.setattr(socket, "getaddrinfo", local)
    with pytest.raises(DiscoveryError, match="unsafe_dns_address"):
        public_addresses("api.crossref.org")

    statuses = iter([302, 429, 200, 200])
    next_headers = iter([{"Location": "http://169.254.169.254/"}, {"Retry-After": "77"},
                         {"Content-Type": "application/pdf", "Content-Length": str(20 * 1024 * 1024)},
                         {"Content-Type": "application/json"}])

    class Response(io.BytesIO):
        def __init__(self):
            super().__init__(b"{}")
            self.status = next(statuses)
            self.headers = next(next_headers)

        def getheader(self, name, default=None):
            return self.headers.get(name, default)

    class Connection:
        def __init__(self, host, **_kwargs):
            assert host in {"arxiv.org", "api.crossref.org"}

        def request(self, verb, path, **_kwargs):
            assert verb == "GET" and path.startswith("/") and not path.startswith("//")

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr("navigator.discovery_http.PinnedHTTPS", Connection)
    for path in ("https://127.0.0.1/test", "//127.0.0.1", "/path\n"):
        with pytest.raises(DiscoveryError, match="unsafe_request_target"):
            DiscoveryHTTP()("crossref", path)
    with pytest.raises(DiscoveryError, match="redirect_refused"):
        DiscoveryHTTP()("arxiv_pdf", "/pdf/2603.12345")
    with pytest.raises(DiscoveryError, match="rate_limited") as limited:
        DiscoveryHTTP()("crossref", "/works")
    assert limited.value.retry_after == 77
    with pytest.raises(DiscoveryError, match="response_too_large"):
        DiscoveryHTTP()("arxiv_pdf", "/pdf/2603.12345")
    assert DiscoveryHTTP()("crossref", "/works") == b"{}"


def test_temporary_connection_failure_retries_at_most_once(monkeypatch):
    seen = []
    def fail(*_args, **_kwargs):
        seen.append(1)
        raise DiscoveryError("provider_unavailable")
    client = DiscoveryHTTP()
    monkeypatch.setattr(client, "_get", fail)
    monkeypatch.setattr("navigator.discovery_http.sleep", lambda _duration: None)
    with pytest.raises(DiscoveryError, match="provider_unavailable"):
        client("crossref", "/works")
    assert len(seen) == 2
