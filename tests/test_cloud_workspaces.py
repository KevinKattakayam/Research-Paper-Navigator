import io
import json
from base64 import urlsafe_b64encode
from urllib.error import HTTPError
from uuid import UUID

import pytest

from navigator.cloud_workspaces import (SupabaseWorkspaces, WorkspaceQuotaReached,
                                        WorkspaceSessionRequired, WorkspaceUnavailable)

ORIGIN = "https://abcdefghijklmnopqrst.supabase.co"
KEY = "sb_publishable_synthetic_fixture"
ID = UUID("a0ac30e1-cabb-4349-ab5b-12d432ddac85")


def token(role="authenticated", **claims):
    body = urlsafe_b64encode(json.dumps({"role": role} | claims).encode()).rstrip(b"=").decode()
    return f"header.{body}.signature"


def test_workspace_client_uses_user_token_and_validates_shape():
    seen = []
    replies = iter([
        [{"id": str(ID), "title": "Climate", "theme": "system", "created_at": "2026-12-03T12:00:00Z"}],
        [],
        False,
    ])
    authenticated = token()

    def open_response(request, *, timeout):
        assert timeout == 5
        assert request.get_header("Apikey") == KEY
        assert request.get_header("Authorization") == f"Bearer {authenticated}"
        seen.append((request.full_url.removeprefix(ORIGIN), json.loads(request.data)))
        return io.BytesIO(json.dumps(next(replies)).encode())

    store = SupabaseWorkspaces(ORIGIN, KEY, open_response=open_response)
    assert store.create(authenticated, " Climate ").id == ID
    assert store.update(authenticated, ID, "Climate tests", "light") is None
    assert store.delete(authenticated, ID) is False
    assert seen == [
        ("/rest/v1/rpc/rpn_create_workspace", {"workspace_title": "Climate"}),
        ("/rest/v1/rpc/rpn_update_workspace", {"workspace_id": str(ID), "workspace_title": "Climate tests",
                                               "workspace_theme": "light"}),
        ("/rest/v1/rpc/rpn_delete_workspace", {"workspace_id": str(ID)}),
    ]


def test_workspace_client_keeps_excess_data_and_non_user_auth_out():
    def unexpectedly_called(*args, **kwargs):
        pytest.fail("This credential must not be forwarded.")

    store = SupabaseWorkspaces(ORIGIN, KEY, open_response=unexpectedly_called)
    for credential in ("", token("service_role"), token(is_anonymous=True)):
        with pytest.raises(WorkspaceSessionRequired):
            store.list(credential)
    with pytest.raises(ValueError, match="publishable"):
        SupabaseWorkspaces(ORIGIN, "sb_secret_synthetic_fixture")
    with pytest.raises(ValueError, match="origin"):
        SupabaseWorkspaces("https://example.com", KEY)

    def error(request, **kwargs):
        raise HTTPError(request.full_url, 400, "test", {},
                        io.BytesIO(b'{"code":"P0001","message":"Workspace quota reached."}'))

    store = SupabaseWorkspaces(ORIGIN, KEY, open_response=error)
    with pytest.raises(WorkspaceQuotaReached):
        store.create(token(), "Fourth")
    with pytest.raises(WorkspaceUnavailable):
        store.list(token())
    store = SupabaseWorkspaces(ORIGIN, KEY, open_response=lambda *a, **kw: io.BytesIO(b" " * 17000))
    with pytest.raises(WorkspaceUnavailable, match="oversized"):
        store.list(token())


def test_cloud_citation_preserves_provenance_and_does_not_accept_another_source():
    paper_id = "a" * 64
    citation_id = f"{paper_id}.1.1"
    source = {"id": citation_id, "paper_id": paper_id, "page": 2, "bbox": [10, 20, 30, 40],
              "section": "Results", "kind": "text", "quote": "Verbatim fixture passage.",
              "provenance": "client_extracted"}
    replies = iter([[source], [], [source | {"id": f"{paper_id}.1.2"}]])

    def open_response(request, **kwargs):
        assert json.loads(request.data) == {"corpus_id": str(ID), "citation_id": citation_id}
        return io.BytesIO(json.dumps(next(replies)).encode())

    store = SupabaseWorkspaces(ORIGIN, KEY, open_response=open_response)
    entry = store.citation(token(), ID, citation_id)
    assert (entry.quote, entry.page, entry.bbox, entry.provenance) == (
        "Verbatim fixture passage.", 2, (10, 20, 30, 40), "client_extracted")
    assert store.citation(token(), ID, citation_id) is None
    with pytest.raises(WorkspaceUnavailable, match="requested citation"):
        store.citation(token(), ID, citation_id)
