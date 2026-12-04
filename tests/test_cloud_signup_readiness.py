import json
from io import BytesIO
from urllib.parse import urlencode

import pytest

from evaluation import cloud_signup_readiness as readiness


class Reply(BytesIO):
    def __init__(self, body, status=200, location=""):
        super().__init__(body)
        self.status = status
        self.headers = {"Location": location}


def test_cloud_probe_distinguishes_provider_entry_from_app_availability():
    requests = []

    def open_response(request, timeout):
        url = request.full_url
        requests.append(url)
        if len(requests) == 1:
            return Reply(b"<title>Research Paper Navigator</title>")
        if len(requests) == 2:
            return Reply(json.dumps({"oauth_providers": []}).encode())
        if len(requests) == 3:
            google = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
                "redirect_uri": readiness.SUPABASE + "/auth/v1/callback",
            })
            return Reply(b"", 302, google)
        return Reply(b"", 302, "https://accounts.google.com/v3/signin/identifier")

    result = readiness.public_probe(open_response)
    assert result["supabase_google_redirect"] and result["google_signin_entry"]
    assert not result["staging_google_advertised"] and not result["production_professional_landing"]


def test_auth_checks_require_exact_callbacks_and_reviewed_hook():
    config = {"external_google_enabled": True, "disable_signup": False,
              "external_anonymous_users_enabled": False, "hook_before_user_created_enabled": True,
              "hook_before_user_created_uri": readiness.HOOK,
              "uri_allow_list": readiness.APP_CALLBACKS[0] + "," + readiness.PRODUCTION + "/**"}
    result = readiness.auth_checks(config)
    assert result["staging_callback_exact"] and not result["production_callback_exact"]
    assert result["reviewed_hook_active"] and result["anonymous_signup_disabled"]
    assert result["google_signup_enabled"] and result["google_provider_enabled"]


def test_staging_update_preserves_other_redirects_and_does_not_add_production():
    config = {"external_google_enabled": True, "mailer_autoconfirm": False,
              "uri_allow_list": "https://existing.example/callback"}
    patch = readiness.staging_update(config)
    assert patch["uri_allow_list"] == "https://existing.example/callback," + readiness.APP_CALLBACKS[0]
    assert patch["hook_before_user_created_uri"] == readiness.HOOK
    assert patch["disable_signup"] is False and patch["external_anonymous_users_enabled"] is False
    with pytest.raises(readiness.StagingError, match="Another signup hook"):
        readiness.staging_update({**config, "hook_before_user_created_enabled": True,
                                  "hook_before_user_created_uri": "https://existing.example/hook"})


def test_saved_auth_token_is_replaced_only_after_server_accepts_it(tmp_path, monkeypatch):
    import stat

    auth_token_path = tmp_path / "auth-management-token"
    tmp_path.chmod(0o700)
    auth_token_path.write_text("previous fixture\n", encoding="ascii")
    fixture = "sbp_fcfixture_auth_token"
    monkeypatch.setattr(readiness, "AUTH_TOKEN_PATH", auth_token_path)
    monkeypatch.setattr(readiness.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(readiness.sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr(readiness, "getpass", lambda _: fixture)
    monkeypatch.setattr(readiness, "fetch", lambda *_args, **_kwargs: (401, "", b""))
    with pytest.raises(readiness.StagingError, match="HTTP 401"):
        readiness.save_verified_auth_token()
    assert auth_token_path.read_text(encoding="ascii") == "previous fixture\n"

    monkeypatch.setattr(readiness, "fetch", lambda *_args, **_kwargs: (200, "", b""))
    readiness.save_verified_auth_token()
    assert auth_token_path.read_text(encoding="ascii").strip() == fixture
    assert stat.S_IMODE(auth_token_path.stat().st_mode) == 0o600
