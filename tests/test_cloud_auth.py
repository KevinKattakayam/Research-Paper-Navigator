import io
import json
from base64 import urlsafe_b64encode
from urllib.error import HTTPError
from uuid import UUID

import pytest

from navigator.cloud_auth import CloudAuthUnavailable, SupabaseAuth
from navigator.cloud_workspaces import WorkspaceSessionRequired

ORIGIN = "https://abcdefghijklmnopqrst.supabase.co"
KEY = "sb_publishable_synthetic_fixture"
USER_ID = UUID("a0ac30e1-cabb-4349-ab5b-12d432ddac85")


def reply(**claims):
    payload = urlsafe_b64encode(json.dumps({"role": "authenticated", "sub": str(USER_ID)} | claims).encode()).decode().rstrip("=")
    return {
        "user": {"id": str(USER_ID)},
        "access_token": f"header.{payload}.signature",
        "refresh_token": "synthetic_refresh_token",
    }


def test_auth_exchange_refresh_and_local_logout():
    sessions = [reply(), reply()]
    seen = []

    def transport(request, *, timeout):
        assert timeout == 10
        assert request.get_header("Apikey") == KEY
        seen.append((request.full_url.removeprefix(ORIGIN), json.loads(request.data),
                     request.get_header("Authorization")))
        return io.BytesIO(json.dumps(sessions.pop(0)).encode() if sessions else b"")

    auth = SupabaseAuth(ORIGIN, KEY, open_response=transport)
    session = auth.sign_in(" researcher@example.test ", "fixture-only")
    assert session.user_id == USER_ID
    assert session.access_token not in repr(session)
    assert session.refresh_token not in repr(session)
    updated = auth.refresh(session.refresh_token)
    auth.sign_out(updated.access_token)
    assert seen == [
        ("/auth/v1/token?grant_type=password", {"email": "researcher@example.test", "password": "fixture-only"}, None),
        ("/auth/v1/token?grant_type=refresh_token", {"refresh_token": session.refresh_token}, None),
        ("/auth/v1/logout?scope=local", {}, f"Bearer {updated.access_token}"),
    ]


def test_auth_rejects_anonymous_and_sanitizes_provider_failure():
    auth = SupabaseAuth(ORIGIN, KEY, open_response=lambda *a, **kw: io.BytesIO(
        json.dumps(reply(is_anonymous=True)).encode()))
    with pytest.raises(CloudAuthUnavailable, match="invalid session"):
        auth.sign_in("researcher@example.test", "fixture-only")
    with pytest.raises(WorkspaceSessionRequired):
        auth.sign_out(reply(role="service_role")["access_token"])

    def transport(request, **kwargs):
        raise HTTPError(request.full_url, 429, "fixture", {}, io.BytesIO(b"sensitive detail"))

    auth = SupabaseAuth(ORIGIN, KEY, open_response=transport)
    with pytest.raises(CloudAuthUnavailable, match="Too many") as failure:
        auth.sign_in("researcher@example.test", "fixture-only")
    assert "sensitive detail" not in str(failure.value)


def test_auth_rejects_session_with_a_mismatched_jwt_subject():
    auth = SupabaseAuth(ORIGIN, KEY, open_response=lambda *a, **kw: io.BytesIO(
        json.dumps(reply(sub=str(UUID(int=1)))).encode()))
    with pytest.raises(CloudAuthUnavailable, match="invalid session"):
        auth.sign_in("researcher@example.test", "fixture-only")
