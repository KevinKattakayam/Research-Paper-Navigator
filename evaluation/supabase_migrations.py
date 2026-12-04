"""Apply the three reviewed staging migrations with the Supabase Management API."""

import argparse
import getpass
import hashlib
import json
import os
import re
import stat
import sys
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from navigator.cloud_errors import http_diagnostic, with_http_diagnostic

PROJECT = "zuidhymdxnsagupkkmkh"
QUERY_URL = f"https://api.supabase.com/v1/projects/{PROJECT}/database/query"
SQL_DIR = Path(__file__).resolve().parents[1] / "supabase"
TOKEN_PATH = Path.home() / ".config" / "rpn-staging" / "management-token"
MIGRATIONS = (
    ("202612030001_cloud_workspaces", "6e502676e7bac7bea33aba42cda7d64defdc7224f662b80e68bd22bd36e6ceb0"),
    ("202612030002_cloud_evidence", "9288fb56886bff2268a71404c51e28e3ce926f175c4049c1f1923d7bf812e6d2"),
    ("202612030003_staging_pdf_storage", "ca4d0e150482361ca470d02a2f34bf2189cc40614948de23e1a72f5fc5b433a0"),
)
VERSIONS = tuple(name.split("_", 1)[0] for name, _ in MIGRATIONS)
PRESENT = "objects_present"
PENDING = "pending"


class StagingError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, redirected_url):
        return None


def checked_token(token):
    if not re.fullmatch(r"sbp_fc[A-Za-z0-9_-]{12,1024}", token):
        raise StagingError("Enter a scoped Supabase Management personal access token.")
    return token


def token_from_file(path=TOKEN_PATH):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="ascii") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise StagingError("The local token file must be an owner-owned, mode-0600 regular file.")
        return checked_token(source.read(2000).strip())


def save_token(path=TOKEN_PATH):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise StagingError("Run setup in your terminal to enter the token securely.")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    info = path.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise StagingError("The staging directory must be owner-owned and mode 0700.")
    token = checked_token(getpass.getpass("Supabase staging Management token: ").strip())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as target:
        target.write(token + "\n")
    print("Saved the staging token to an owner-only local file.")


def query(token, sql, *, read_only, open_response=None):
    request = Request(
        QUERY_URL,
        data=json.dumps({"query": sql, "read_only": read_only}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    open_response = open_response or build_opener(ProxyHandler({}), NoRedirect()).open
    try:
        with open_response(request, timeout=20) as response:
            body = response.read(65537)
        if len(body) > 65536:
            raise StagingError("Supabase returned an oversized response.")
        return json.loads(body)
    except HTTPError as error:
        diagnostic = http_diagnostic(error)
        raise with_http_diagnostic(
            StagingError(f"Supabase Management API returned HTTP {error.code}."), diagnostic,
        ) from None
    except (OSError, HTTPException, ValueError):
        raise StagingError("Could not verify the Management API response. Run status before any retry.") from None


def migration_state(rows):
    if not isinstance(rows, list) or len(rows) != len(MIGRATIONS):
        raise StagingError("Unexpected preflight response.")
    if any(not isinstance(row, dict) for row in rows):
        raise StagingError("Unexpected preflight row.")
    if tuple(row.get("version") for row in rows) != VERSIONS:
        raise StagingError("Unexpected preflight versions.")
    states = [row.get("status") for row in rows]
    if any(state not in (PRESENT, PENDING) for state in states):
        raise StagingError("The schema is partial or unknown. Reconcile it before applying SQL.")
    if states != sorted(states):
        raise StagingError("The schema is out of migration order.")
    bucket_ready = rows[0].get("bucket_ready")
    if type(bucket_ready) is not bool or any(row.get("bucket_ready") is not bucket_ready for row in rows):
        raise StagingError("Unexpected bucket verification result.")
    return states, bucket_ready


def migrate(send_query, *, apply):
    preflight = (SQL_DIR / "checks" / "staging_migration_status.sql").read_text(encoding="utf-8")
    states, bucket_ready = migration_state(send_query(preflight, read_only=True))
    for version, state in zip(VERSIONS, states, strict=True):
        print(f"{version} {state}")
    print(f"bucket_ready={str(bucket_ready).lower()}")
    if not apply:
        return
    if not bucket_ready:
        raise StagingError("Verify the private 2 MiB PDF-only staging bucket before applying migrations.")
    reviewed_sql = []
    for name, digest in MIGRATIONS:
        contents = (SQL_DIR / "migrations" / f"{name}.sql").read_bytes()
        if hashlib.sha256(contents).hexdigest() != digest:
            raise StagingError(f"Reviewed migration checksum mismatch: {name}")
        reviewed_sql.append(contents.decode("utf-8"))
    for index, sql in enumerate(reviewed_sql):
        if states[index] == PRESENT:
            continue
        send_query(sql, read_only=False)
        states[index] = PRESENT
        if migration_state(send_query(preflight, read_only=True)) != (states, True):
            raise StagingError(f"Postflight verification failed for {VERSIONS[index]}.")
        print(f"{VERSIONS[index]} verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("save-token", "status", "apply"))
    args = parser.parse_args()
    try:
        if args.action == "save-token":
            save_token()
            return
        token = token_from_file()
        migrate(lambda sql, **options: query(token, sql, **options), apply=args.action == "apply")
    except FileNotFoundError:
        parser.exit(1, "A required local staging file is missing. Check token setup and the repository.\n")
    except (StagingError, OSError, UnicodeError) as error:
        message = str(error) if isinstance(error, StagingError) else "Could not read or create the protected staging file."
        parser.exit(1, f"{message}\n")


if __name__ == "__main__":
    main()
