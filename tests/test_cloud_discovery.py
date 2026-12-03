import json
from uuid import UUID

from navigator.cloud_discovery import CloudDiscovery
from navigator.discovery import SearchFilters


def test_cloud_discovery_normalizes_doi_and_scopes_cache():
    calls = []

    def fetch(provider, url):
        calls.append((provider, url))
        return json.dumps({"message": {"total-results": 1, "items": [{
            "DOI": "10.1234/Example", "title": ["A real metadata schema"],
        }]}}).encode()

    discover = CloudDiscovery(fetch)
    workspace = UUID(int=1)
    account = UUID(int=2)
    filters = SearchFilters(query="climate", providers=["crossref"])
    first = discover.search(account, workspace, filters)
    assert first["records"][0]["primary"]["doi"] == "10.1234/example"
    assert discover.search(account, workspace, filters)["cached"]
    assert not discover.search(UUID(int=3), workspace, filters)["cached"]
    assert len(calls) == 2
