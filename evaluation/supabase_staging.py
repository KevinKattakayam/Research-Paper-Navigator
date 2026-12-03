"""Two-account Supabase staging check. Run interactively on a dedicated Free project."""

import argparse
import getpass
import os
import sys
from contextlib import ExitStack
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


def expect_storage_denial(label, action, *, statuses=(400, 401, 403, 404)):
    with operation(label):
        try:
            action()
        except PdfStorageError as error:
            if error.status in statuses:
                return
            raise
        raise AcceptanceFailure(label, "Storage unexpectedly allowed the request.")


def verify_public_denial(store, workspace_id, slot, *, phase):
    public_url = f"{store._origin}/storage/v1/object/public/{BUCKET}/{workspace_id}/slot-{slot}.pdf"
    for audience, headers in (
        ("no key", {}),
        ("publishable key", {"apikey": store._key}),
    ):
        label = f"Storage public URL {phase} ({audience})"
        with operation(label):
            request = Request(public_url, headers={**headers, "Cache-Control": "no-cache, no-store"})
            try:
                with store._open(request, timeout=5) as response:
                    raise AcceptanceFailure(label, "Public object URL returned a successful response.",
                                            status=response.status)
            except HTTPError as error:
                status, code = http_diagnostic(error)
                if status not in (400, 401, 403, 404):
                    raise AcceptanceFailure(label, "Could not establish anonymous denial.",
                                            status=status, provider_code=code) from error


def owner_read_after_deletion(store, token, workspace_id, slot, *, fresh):
    label = f"Storage owner read after deletion ({'fresh URL' if fresh else 'previously read URL'})"
    observed = []

    def probe():
        store.download(token, workspace_id, slot, fresh=fresh, observe=lambda *info: observed.append(info))
        status, cache = observed[0]
        detail = f"Deleted PDF bytes were served. CDN status: {cache or 'unavailable'}."
        raise AcceptanceFailure(label, detail, status=status)

    expect_storage_denial(label, probe, statuses=(400, 404))


def verify_post_delete(store, a, b, workspace_id, slot, *, check_object=None):
    # Run the fresh, canonical, cross-account and public probes even if one fails.
    # ExitStack preserves previous failures in the exception chain.
    with ExitStack() as checks:
        if check_object is not None:
            checks.callback(check_object, workspace_id, slot, present=False)
        checks.callback(verify_public_denial, store, workspace_id, slot, phase="after deletion")
        checks.callback(expect_storage_denial, "Storage cross-account read after deletion",
                        lambda: store.download(b, workspace_id, slot))
        for fresh in (True, False):
            checks.callback(owner_read_after_deletion, store, a, workspace_id, slot, fresh=fresh)
    with operation("Storage repeated deletion"):
        if store.delete(a, workspace_id, slot, missing_ok=True) is not False:
            raise AcceptanceFailure("Storage repeated deletion", "The API reported removing the key twice.")
        if check_object is not None:
            check_object(workspace_id, slot, present=False)


def verify_storage(store, a, b, workspace_id, *, check_object=None):
    fixture = synthetic_pdf()
    slot = 4
    expect_storage_denial("Storage initial owner read", lambda: store.download(a, workspace_id, slot))
    with operation("Storage owner upload"):
        store.upload(a, workspace_id, slot, fixture)
    try:
        if check_object is not None:
            check_object(workspace_id, slot, present=True)
        with operation("Storage exact owner download"):
            if store.download(a, workspace_id, slot) != fixture:
                raise AcceptanceFailure("Storage exact owner download", "Downloaded bytes differ from the fixture.")
        expect_storage_denial("Storage cross-account download", lambda: store.download(b, workspace_id, slot))
        expect_storage_denial("Storage cross-account upload", lambda: store.upload(b, workspace_id, 3, fixture))
        verify_public_denial(store, workspace_id, slot, phase="before deletion")
    finally:
        with operation("Storage owner deletion"):
            receipt = []
            store.delete(a, workspace_id, slot, observe=lambda status, _: receipt.append(status))
            if check_object is not None:
                print(f"Storage delete HTTP {receipt[0]}: exact requested object matched in the affected list.")
    verify_post_delete(store, a, b, workspace_id, slot, check_object=check_object)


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
