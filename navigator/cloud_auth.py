"""Server-side Supabase Auth transport for the persistent workspace pilot."""

import json
import re
from dataclasses import dataclass, field
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request
from uuid import UUID

from navigator.cloud_errors import http_diagnostic, with_http_diagnostic
from navigator.cloud_workspaces import SupabaseProject, WorkspaceSessionRequired, _user_jwt

MAX_AUTH_RESPONSE = 32 * 1024
OPAQUE_TOKEN = re.compile(r"[A-Za-z0-9_-]{1,2048}")
OAUTH_PROVIDERS = ("google", "github")


class CloudAuthUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class CloudSession:
    user_id: UUID
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)


class SupabaseAuth(SupabaseProject):
    def oauth_url(self, provider, callback, challenge):
        if provider not in OAUTH_PROVIDERS or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge):
            raise ValueError("Invalid OAuth provider or PKCE challenge.")
        params = {"provider": provider, "redirect_to": callback,
                  "code_challenge": challenge, "code_challenge_method": "s256"}
        return f"{self._origin}/auth/v1/authorize?{urlencode(params)}"

    def exchange_oauth_code(self, code, verifier):
        if not OPAQUE_TOKEN.fullmatch(code) or not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", verifier):
            raise WorkspaceSessionRequired("Start a new sign-in to continue.")
        return self._exchange("pkce", {"auth_code": code, "code_verifier": verifier})

    def _post(self, path, payload, *, access_token=None):
        headers = {"apikey": self._key, "Content-Type": "application/json", "Accept": "application/json"}
        if access_token is not None:
            headers["Authorization"] = f"Bearer {access_token}"
        request = Request(f"{self._origin}/auth/v1/{path}", data=json.dumps(payload).encode(), headers=headers)
        try:
            with self._open(request, timeout=10) as response:
                body = response.read(MAX_AUTH_RESPONSE + 1)
        except HTTPError as error:
            diagnostic = http_diagnostic(error)
            if error.code in (400, 401, 403, 422):
                raise with_http_diagnostic(WorkspaceSessionRequired("Supabase did not accept this sign-in or session."), diagnostic) from None
            if error.code == 429:
                raise with_http_diagnostic(CloudAuthUnavailable("Too many sign-in requests. Try again later."), diagnostic) from None
            raise with_http_diagnostic(CloudAuthUnavailable("Supabase Auth is unavailable."), diagnostic) from None
        except (OSError, HTTPException):
            raise CloudAuthUnavailable("Supabase Auth is unavailable.") from None
        if len(body) > MAX_AUTH_RESPONSE:
            raise CloudAuthUnavailable("Supabase Auth returned an oversized response.")
        return body

    def _exchange(self, grant, payload):
        body = self._post(f"token?grant_type={grant}", payload)
        try:
            data = json.loads(body)
            user = data["user"]
            session = CloudSession(UUID(user["id"]), data["access_token"], data["refresh_token"])
            valid = (
                user.get("is_anonymous") is not True
                and _user_jwt(session.access_token, subject=session.user_id)
                and OPAQUE_TOKEN.fullmatch(session.refresh_token)
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            valid = False
        if not valid:
            raise CloudAuthUnavailable("Supabase Auth returned an invalid session.")
        return session

    def sign_in(self, email, password):
        if not isinstance(email, str) or not 1 <= len(email := email.strip()) <= 254:
            raise ValueError("Enter an email address.")
        if not isinstance(password, str) or not 1 <= len(password.encode("utf-8")) <= 1024:
            raise ValueError("Enter a password within the supported length.")
        return self._exchange("password", {"email": email, "password": password})

    def refresh(self, refresh_token):
        if not isinstance(refresh_token, str) or not OPAQUE_TOKEN.fullmatch(refresh_token):
            raise WorkspaceSessionRequired("Sign in to renew your session.")
        return self._exchange("refresh_token", {"refresh_token": refresh_token})

    def sign_out(self, access_token):
        if not _user_jwt(access_token):
            raise WorkspaceSessionRequired("Sign in to end this session.")
        self._post("logout?scope=local", {}, access_token=access_token)
