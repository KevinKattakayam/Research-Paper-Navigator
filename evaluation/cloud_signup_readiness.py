"""Check public cloud signup and the scoped Supabase Auth configuration without printing secrets."""

import argparse
from getpass import getpass
import json
import os
import stat
import sys
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from evaluation.supabase_migrations import PROJECT, TOKEN_PATH, NoRedirect, StagingError, checked_token, query, token_from_file

STAGING = "https://rpn-cloud-staging-34730be.onrender.com"
PRODUCTION = "https://research-paper-navigator-jj1u.onrender.com"
SUPABASE = f"https://{PROJECT}.supabase.co"
AUTH_CONFIG = f"https://api.supabase.com/v1/projects/{PROJECT}/config/auth"
AUTH_TOKEN_PATH = TOKEN_PATH.with_name("auth-management-token")
HOOK = "pg-functions://postgres/public/rpn_gate_public_signup"
APP_CALLBACKS = tuple(origin + "/auth/callback" for origin in (STAGING, PRODUCTION))
HOOK_CHECK = """
select coalesce(has_function_privilege('supabase_auth_admin',
    to_regprocedure('public.rpn_gate_public_signup(jsonb)'), 'execute'), false)
  and not coalesce(has_function_privilege('anon',
    to_regprocedure('public.rpn_gate_public_signup(jsonb)'), 'execute'), true)
  and not coalesce(has_function_privilege('authenticated',
    to_regprocedure('public.rpn_gate_public_signup(jsonb)'), 'execute'), true)
  and exists (select 1 from pg_class where oid = to_regclass('rpn_cloud.public_signup_days')
    and relrowsecurity and relforcerowsecurity) as ready
"""


def fetch(url, *, method=None, json_body=None, headers=None, opener=None):
    opener = opener or build_opener(ProxyHandler({}), NoRedirect()).open
    request = Request(url, data=json_body, headers=headers or {}, method=method)
    try:
        with opener(request, timeout=15) as response:
            return response.status, response.headers.get("Location", ""), response.read(262145)
    except HTTPError as error:
        with error:
            return error.code, error.headers.get("Location", ""), b""
    except OSError:
        return None, "", b""


def public_probe(opener=None):
    production, _, html = fetch(PRODUCTION + "/", opener=opener)
    staging, _, capabilities = fetch(STAGING + "/api/cloud/capabilities", opener=opener)
    settings = json.loads(capabilities) if staging == 200 else {}
    authorizer = SUPABASE + "/auth/v1/authorize?" + urlencode({
        "provider": "google", "redirect_to": APP_CALLBACKS[0],
    })
    status, location, _ = fetch(authorizer, opener=opener)
    url = urlsplit(location)
    callback = parse_qs(url.query).get("redirect_uri", [])
    forwards = (status == 302 and url.scheme == "https" and url.netloc == "accounts.google.com"
                and url.path == "/o/oauth2/v2/auth" and callback == [SUPABASE + "/auth/v1/callback"])
    # Stop at Google's public sign-in entry point. No credentials or consent are submitted.
    google, google_location, _ = fetch(location, opener=opener) if forwards else (None, "", b"")
    google_url = urlsplit(google_location)
    return {
        "production_http": production,
        "production_professional_landing": b"Research Paper Navigator | Evidence-led research" in html,
        "staging_capabilities_http": staging,
        "staging_google_advertised": "google" in (settings.get("oauth_providers") or []),
        "supabase_google_redirect": forwards,
        "google_signin_entry": (google in {302, 303} and google_url.netloc == "accounts.google.com"
                                and google_url.path.startswith("/v3/signin/")),
    }


def auth_checks(config):
    redirects = {item.strip() for item in (config.get("uri_allow_list") or "").split(",")}
    return {
        "google_provider_enabled": config.get("external_google_enabled") is True,
        "google_signup_enabled": config.get("disable_signup") is False,
        "anonymous_signup_disabled": config.get("external_anonymous_users_enabled") is False,
        "reviewed_hook_active": (config.get("hook_before_user_created_enabled") is True
                                 and config.get("hook_before_user_created_uri") == HOOK),
        "staging_callback_exact": APP_CALLBACKS[0] in redirects,
        "production_callback_exact": APP_CALLBACKS[1] in redirects,
    }


def staging_update(config):
    if config.get("external_google_enabled") is not True:
        raise StagingError("Enable the saved Google provider before opening registration.")
    if config.get("hook_before_user_created_enabled") and config.get("hook_before_user_created_uri") != HOOK:
        raise StagingError("Another signup hook is already active. Review it before changing Auth.")
    if config.get("mailer_autoconfirm") is not False:
        raise StagingError("Verify email confirmation is required before opening registration.")
    redirects = [value.strip() for value in (config.get("uri_allow_list") or "").split(",") if value.strip()]
    if APP_CALLBACKS[0] not in redirects:
        redirects.append(APP_CALLBACKS[0])
    return {
        "disable_signup": False,
        "external_anonymous_users_enabled": False,
        "hook_before_user_created_enabled": True,
        "hook_before_user_created_uri": HOOK,
        "uri_allow_list": ",".join(redirects),
    }


def enable_staging_signup():
    token = token_from_file(AUTH_TOKEN_PATH)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    status, _, body = fetch(AUTH_CONFIG, headers=headers)
    if status != 200:
        raise StagingError(f"Auth readback returned HTTP {status}.")
    patch = staging_update(json.loads(body))
    result = query(token_from_file(), HOOK_CHECK, read_only=True)
    if result != [{"ready": True}]:
        raise StagingError("The reviewed signup hook or protected quota table is unavailable.")
    status, _, _ = fetch(AUTH_CONFIG, headers=headers, method="PATCH", json_body=json.dumps(patch).encode())
    if status != 200:
        raise StagingError(f"Auth update returned HTTP {status}. Run the read-only check before retrying.")
    status, _, body = fetch(AUTH_CONFIG, headers=headers)
    if status != 200 or any(json.loads(body).get(key) != value for key, value in patch.items()):
        raise StagingError("Auth postflight did not confirm every intended setting.")
    return auth_checks(json.loads(body))


def allow_production_callback():
    token = token_from_file(AUTH_TOKEN_PATH)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    status, _, body = fetch(AUTH_CONFIG, headers=headers)
    if status != 200:
        raise StagingError(f"Auth readback returned HTTP {status}.")
    config = json.loads(body)
    checks = auth_checks(config)
    if not all(value for name, value in checks.items() if name != "production_callback_exact"):
        raise StagingError("The protected staging signup settings must be active before adding production.")
    if checks["production_callback_exact"]:
        return checks
    redirects = [value.strip() for value in (config.get("uri_allow_list") or "").split(",") if value.strip()]
    patch = {"uri_allow_list": ",".join([*redirects, APP_CALLBACKS[1]])}
    status, _, _ = fetch(AUTH_CONFIG, headers=headers, method="PATCH", json_body=json.dumps(patch).encode())
    if status != 200:
        raise StagingError(f"Auth update returned HTTP {status}. Run the read-only check before retrying.")
    status, _, body = fetch(AUTH_CONFIG, headers=headers)
    if status != 200:
        raise StagingError(f"Auth postflight returned HTTP {status}.")
    checks = auth_checks(json.loads(body))
    if not all(checks.values()):
        raise StagingError("Auth postflight did not confirm the exact callbacks and protected signup settings.")
    return checks


def save_verified_auth_token():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise StagingError("Run this command in your terminal to enter the token securely.")
    parent = AUTH_TOKEN_PATH.parent
    parent.mkdir(mode=0o700, exist_ok=True)
    info = parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise StagingError("The staging directory must be owner-owned and mode 0700.")
    token = checked_token(getpass("Supabase project-scoped Auth token: ").strip())
    status, _, _ = fetch(AUTH_CONFIG, headers={"Authorization": f"Bearer {token}"})
    if status != 200:
        raise StagingError(f"Auth verification returned HTTP {status}. The saved token was unchanged.")
    with NamedTemporaryFile(mode="w", encoding="ascii", dir=parent, delete=False) as temp:
        path = temp.name
        try:
            temp.write(token + "\n")
            temp.flush()
            os.replace(path, AUTH_TOKEN_PATH)
        finally:
            if os.path.exists(path):
                os.unlink(path)
    print("Verified Auth read access and saved the token to the owner-only file.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--management", action="store_true", help="Read Auth settings using a scoped token.")
    action.add_argument("--save-auth-token", action="store_true", help="Verify and save or replace the project-scoped Auth token.")
    action.add_argument("--enable-staging-signup", action="store_true", help="Activate the reviewed signup hook and exact staging callback.")
    action.add_argument("--allow-production-callback", action="store_true",
                        help="Add the exact production callback without deploying or enabling the app.")
    args = parser.parse_args()
    if args.save_auth_token:
        try:
            save_verified_auth_token()
        except StagingError as error:
            parser.exit(1, f"{error}\n")
        except OSError:
            parser.exit(1, "Could not write the owner-only Auth token file.\n")
        return
    if args.enable_staging_signup or args.allow_production_callback:
        try:
            configure = enable_staging_signup if args.enable_staging_signup else allow_production_callback
            print(json.dumps(configure(), indent=2))
        except StagingError as error:
            parser.exit(1, f"{error}\n")
        except (OSError, ValueError):
            parser.exit(1, "Could not use the scoped Auth and database sessions. Run the read-only check.\n")
        return
    results = public_probe()
    if args.management:
        try:
            try:
                token = token_from_file(AUTH_TOKEN_PATH)
            except FileNotFoundError:
                token = token_from_file()
        except (OSError, RuntimeError):
            results["management_auth_config_http"] = None
        else:
            status, _, body = fetch(AUTH_CONFIG, headers={"Authorization": f"Bearer {token}"})
            results["management_auth_config_http"] = status
            if status == 200:
                results["management"] = auth_checks(json.loads(body))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
