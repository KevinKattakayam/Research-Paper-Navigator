"""Two-account Supabase staging check. Run interactively on a dedicated Free project."""

import argparse
import getpass
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request

from evaluation.staging_diagnostics import AcceptanceFailure, operation
from navigator.cloud_errors import http_diagnostic
from navigator.cloud_auth import CloudAuthUnavailable, SupabaseAuth
from navigator.cloud_pdf_storage import BUCKET, PdfStorageError, SupabaseStagingPdfs
from navigator.cloud_workspaces import SupabaseWorkspaces, WorkspaceSessionRequired


def sign_in(store, label):
    email = input(f"Staging account {label} email: ").strip()
    password = getpass.getpass(f"Staging account {label} password: ")
    try:
        return store.sign_in(email, password)
    except (CloudAuthUnavailable, WorkspaceSessionRequired, ValueError):
        raise SystemExit(f"Staging account {label} could not sign in.") from None


def staging_workspace(store, token, label):
    title = f"RPN staging fixture {label}"
    existing = [row for row in store.list(token) if row.title == title]
    if len(existing) > 1:
        raise SystemExit(f"Staging account {label} has duplicate fixture workspaces.")
    return existing[0] if existing else store.create(token, title)


def synthetic_pdf():
    """Build a tiny, valid fixture without loading a parser or external data."""
    stream = b"BT /F1 14 Tf 24 72 Td (RPN staging fixture) Tj ET\n"
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 220 110] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"endstream",
    )
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, value in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{number} 0 obj\n".encode() + value + b"\nendobj\n")
    start = len(data)
    data.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return bytes(data)


def expect_storage_denial(label, action):
    with operation(label):
        try:
            action()
        except PdfStorageError as error:
            # Storage may mask an absent/private key behind a 400 or 404.
            if error.status in (400, 401, 403, 404):
                return
            raise
        raise AcceptanceFailure(label, "Storage unexpectedly allowed the request.")


def verify_storage(store, a, b, workspace_id):
    fixture = synthetic_pdf()
    slot = 4
    expect_storage_denial("Storage initial owner read", lambda: store.download(a, workspace_id, slot))
    # Upload does not upsert. A collision leaves any existing object alone.
    with operation("Storage owner upload"):
        store.upload(a, workspace_id, slot, fixture)
    try:
        with operation("Storage exact owner download"):
            if store.download(a, workspace_id, slot) != fixture:
                raise AcceptanceFailure("Storage exact owner download", "Downloaded bytes differ from the fixture.")
        expect_storage_denial("Storage cross-account download", lambda: store.download(b, workspace_id, slot))
        expect_storage_denial("Storage cross-account upload", lambda: store.upload(b, workspace_id, 3, fixture))
        public_url = f"{store._origin}/storage/v1/object/public/{BUCKET}/{workspace_id}/slot-{slot}.pdf"
        for label, headers in (
            ("Storage public URL without a key", {}),
            ("Storage public URL with an anonymous key", {"apikey": store._key}),
        ):
            with operation(label):
                try:
                    with store._open(Request(public_url, headers=headers), timeout=5) as response:
                        raise AcceptanceFailure(label, "The public object URL returned a successful response.",
                                                status=response.status)
                except HTTPError as error:
                    status, code = http_diagnostic(error)
                    if status not in (400, 401, 403, 404):
                        raise AcceptanceFailure(label, "Could not establish anonymous denial.",
                                                status=status, provider_code=code) from error
    finally:
        with operation("Storage owner deletion"):
            store.delete(a, workspace_id, slot)
    expect_storage_denial("Storage read after deletion", lambda: store.download(a, workspace_id, slot))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("catalogue", "storage"))
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise SystemExit("Run the staging check in a terminal to enter account passwords securely.")
    origin = os.environ.get("RPN_STAGING_SUPABASE_URL", "").strip()
    key = os.environ.get("RPN_STAGING_SUPABASE_PUBLISHABLE_KEY", "").strip()
    store = SupabaseWorkspaces(origin, key)
    auth = SupabaseAuth(origin, key)
    account_a = sign_in(auth, "A")
    account_b = sign_in(auth, "B")
    if account_a.user_id == account_b.user_id:
        raise SystemExit("Supply two distinct staging Auth users.")
    a, b = account_a.access_token, account_b.access_token
    first = staging_workspace(store, a, "A")
    second = staging_workspace(store, b, "B")
    if first.id in {item.id for item in store.list(b)} or second.id in {item.id for item in store.list(a)}:
        raise RuntimeError("Workspace listing crossed the ownership boundary.")
    if store.update(b, first.id, "Unexpected update", "light") is not None:
        raise RuntimeError("Cross-account workspace update succeeded.")
    if first.id not in {item.id for item in store.list(a)}:
        raise RuntimeError("Created workspace could not be read.")
    print(f"Workspace A: {first.id}\nWorkspace B: {second.id}")
    if args.check == "storage":
        verify_storage(SupabaseStagingPdfs(origin, key), a, b, first.id)
        print("Private synthetic PDF upload, exact download, denied cross-account access and cleanup passed.")
    else:
        account_a = auth.refresh(account_a.refresh_token)
        if first.id not in {item.id for item in store.list(account_a.access_token)}:
            raise RuntimeError("The workspace was not available after renewing the session.")
        print("Two signed-in staging accounts passed workspace isolation and session renewal checks.")
    auth.sign_out(account_a.access_token)
    auth.sign_out(account_b.access_token)
    print("Both fixture sessions signed out locally.")


if __name__ == "__main__":
    main()
