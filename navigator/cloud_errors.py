"""Bounded Supabase error metadata suitable for staging diagnostics."""

import json

ERROR_CODES = {
    "42501", "23503", "P0001", "PGRST202", "PGRST301",
    "bad_jwt", "email_not_confirmed", "email_provider_disabled",
    "invalid_credentials", "over_request_rate_limit", "session_not_found",
    "signup_disabled", "user_not_found", "validation_failed", "not_admin",
    "InvalidJWT", "InvalidMimeType", "EntityTooLarge", "NoSuchBucket",
    "NoSuchKey", "AccessDenied", "ResourceAlreadyExists", "InvalidRequest",
    "DatabaseError", "InvalidApiKey", "not_found", "unauthorized", "already_exists",
}


def http_diagnostic(response, *, body=None):
    """Keep the HTTP status and known codes, never messages, details or headers."""
    try:
        with response:
            raw = body if body is not None else response.read(2048)
    except OSError:
        return response.code, None
    try:
        payload = json.loads(raw)
    except (UnicodeError, ValueError):
        payload = {}
    code = None
    if isinstance(payload, dict):
        code = next((
            value for name in ("code", "error_code", "error")
            if isinstance(value := payload.get(name), str) and value in ERROR_CODES
        ), None)
    return response.code, code


def with_http_diagnostic(error, diagnostic):
    error.status, error.provider_code = diagnostic
    return error
