# Supabase Free staging setup

Use the dedicated Research-Paper-Navigator project on the Free plan. Keep the live Render service and its configuration as they are during this stage. The project should contain generated fixtures only. Free projects have a 500 MB database limit, 1 GB object storage, 5 GB uncached and 5 GB cached egress, and may pause after one week of inactivity. This pilot caps PDF storage at 16 MiB, excluding any unrelated bucket. [Supabase pricing](https://supabase.com/pricing)

## Apply the migrations

Keep the Data API enabled, automatic grants disabled, and automatic RLS enabled. Keep `rpn_cloud` out of the Data API's exposed schemas. The migrations grant explicit access to named authenticated RPCs and use invoker permissions. They do not depend on automatic grants.

1. In **Storage → New bucket**, create `rpn-staging-pdfs` as **Private**. Set the file-size limit to **2 MiB (2,097,152 bytes)** and allowed MIME types to **application/pdf**. Keep versioning disabled. The storage migration checks these settings and fails on a mismatch. Create and remove objects through Storage, so metadata and the underlying files stay in sync. [Create a bucket](https://supabase.com/docs/guides/storage/buckets/creating-buckets) · [Storage schema](https://supabase.com/docs/guides/storage/schema/design)
2. In the staging project's **SQL Editor → New query**, paste and run [staging_migration_status.sql](../supabase/checks/staging_migration_status.sql). This is a read-only inventory. `pending` means none of that migration's checked objects exist. `objects_present` means skip rerunning it and verify its provenance if an earlier run is uncertain. `partial_stop` or a later migration present before an earlier one means stop and reconcile the schema first. Check `bucket_ready` before the Storage migration. The inventory does not certify policy definitions or write to a migration ledger.
3. In separate new queries, paste the **entire file** for each pending migration and click **Run**, in this order. Each file has its own transaction. Continue only after the previous query succeeds. Run the read-only inventory again to confirm all rows show `objects_present` and `bucket_ready` is true.

   1. [202612030001_cloud_workspaces.sql](../supabase/migrations/202612030001_cloud_workspaces.sql)
   2. [202612030002_cloud_evidence.sql](../supabase/migrations/202612030002_cloud_evidence.sql)
   3. [202612030003_staging_pdf_storage.sql](../supabase/migrations/202612030003_staging_pdf_storage.sql)

### Terminal alternative

The HTTPS Management API can run the reviewed SQL even if port 5432 is unreachable. In **Account → Access Tokens**, create a short-lived scoped token limited to staging project `zuidhymdxnsagupkkmkh` with **Database → Read and write**. From a local terminal at the repository root, run:

```bash
python3 -m evaluation.supabase_migrations save-token
python3 -m evaluation.supabase_migrations status
python3 -m evaluation.supabase_migrations apply
```

The first command prompts without echo and saves an owner-only file under `~/.config/rpn-staging`. An operator handing off the task to an agent runs only `save-token`. The runner verifies the three pinned migration hashes and checks schema state before and after each write. It targets only the named staging project. If a request times out, run `status` before attempting any retry. This path executes the same transactions as the SQL Editor and does not update the CLI migration ledger. Revoke the token and remove the local file when staging administration is complete. [Scoped access tokens](https://supabase.com/docs/guides/platform/personal-access-tokens) · [Management query endpoint](https://supabase.com/docs/reference/api/v1-run-a-query)

### Session pooler

For terminal-based migrations, open **Connect → Session pooler** and copy the host, database and user fields into a local `pg_service.conf`. Use the session pooler when your connection requires IPv4. Use the project's trusted CA certificate from the dashboard or the system-root option provided by your libpq version. Verify the hostname with `verify-full`. Keep the database password in your password manager and enter it only at the `psql` prompt. Do not place it in this file, in a connection URI in shell history, or in chat. [Supabase connection guidance](https://supabase.com/docs/guides/database/connecting-to-postgres) · [PostgreSQL TLS verification](https://www.postgresql.org/docs/current/libpq-ssl.html)

The staging project is `https://zuidhymdxnsagupkkmkh.supabase.co` (ref `zuidhymdxnsagupkkmkh`). Copy the pooler hostname and certificate from the dashboard, rather than deriving them from this URL. Example service file with the dashboard values filled in:

```ini
[rpn-staging]
host=YOUR_SESSION_POOLER_HOST
port=5432
dbname=postgres
user=postgres.YOUR_PROJECT_REF
sslmode=verify-full
sslrootcert=/absolute/path/to/the/trusted-ca.crt
```

Save it outside the repository with mode 0600. From your terminal at the repository root, run the following for migrations that are still pending:

```bash
export PGSERVICEFILE="$HOME/.config/rpn-staging/pg_service.conf"
psql -X -W "service=rpn-staging" -v ON_ERROR_STOP=1 \
  -f supabase/migrations/202612030001_cloud_workspaces.sql \
  -f supabase/migrations/202612030002_cloud_evidence.sql \
  -f supabase/migrations/202612030003_staging_pdf_storage.sql
```

If you want the agent to apply the migrations from this machine, you can create the libpq password file locally without putting its password in an argument, environment variable or transcript. Run this in your own terminal after saving the service file:

```bash
python3 - <<'PY_LOCAL'
from configparser import ConfigParser
from getpass import getpass
from os import O_CREAT, O_EXCL, O_WRONLY, fdopen, open as open_private
from pathlib import Path

directory = Path.home() / ".config" / "rpn-staging"
config = ConfigParser(interpolation=None)
with (directory / "pg_service.conf").open() as source:
    config.read_file(source)
service = config["rpn-staging"]
if service["sslmode"] != "verify-full" or service["user"] != "postgres.zuidhymdxnsagupkkmkh":
    raise SystemExit("Check the staging project reference and TLS mode.")

def escape(field):
    if "\n" in field or "\r" in field:
        raise ValueError("libpq password fields must be one line.")
    return field.replace("\\", "\\\\").replace(":", "\\:")

fields = [service["host"], service.get("port", "5432"), service["dbname"], service["user"],
          getpass("Staging database password: ")]
with fdopen(open_private(directory / "pgpass", O_CREAT | O_EXCL | O_WRONLY, 0o600), "w") as target:
    target.write(":".join(map(escape, fields)) + "\n")
PY_LOCAL
```

The path must be new. If it already exists, manage it in your credential store instead of overwriting it. The agent will use `PGSERVICEFILE` and `PGPASSFILE` pointing only to those local files. Remove the password file when it is no longer needed. The database connection is for migrations and staging administration. The application adapter uses the project's HTTPS Data API and the requesting user's signed Auth token.

## Configure the two-account smoke test

For a disposable end-to-end run on the existing staging project, use the locked Python environment and run `python -m evaluation.supabase_acceptance` in your own terminal. It uses the saved Management token for the schema preflight and generated evidence fixture. It prompts without echo for the project's publishable key and a temporary staging secret key. Create the temporary key under **Settings → API Keys**, and revoke it after the run. The key stays in process memory and is used only for Auth Admin operations. The runner creates two confirmed accounts without sending email, verifies workspace and evidence isolation, verifies private PDF upload, size and MIME denial, session renewal and deletion, and removes its fixtures. If object cleanup fails, it keeps the fixture account available for cleanup via Storage. [Auth Admin create-user documentation](https://supabase.com/docs/reference/javascript/auth-admin-createuser)

The runner prints the failing operation, HTTP status when present, and a recognized Supabase error code when available. Raw responses, credentials, headers, and fixture account identifiers are omitted. A second line may report a cleanup failure following the original error. Before retrying any unexpected public or cross-account success, review the named operation and the staging project policies. [Storage error codes](https://supabase.com/docs/guides/storage/debugging/error-codes)

Deletion verification uses the same `rpn-staging-pdfs/<workspace-id>/slot-4.pdf` object throughout. The first Storage `DELETE` must return exactly the requested object in its affected list. The runner then checks the earlier authenticated URL, a fresh authenticated URL, the other account, both anonymous modes, and the exact `storage.objects` row. It reports an allowlisted CDN status when deleted bytes are returned. A fresh URL denial and an absent row are insufficient if the earlier URL still serves the PDF. A repeated `DELETE` must return an empty affected list. Fixture paper and citation cleanup uses the existing foreign keys after Storage removal. No step deletes Storage metadata directly. [Supabase deletion](https://supabase.com/docs/guides/storage/management/delete-objects) · [Supabase CDN behavior](https://supabase.com/docs/guides/storage/cdn/fundamentals)

## Backend-only PDF cutover proposal

The original fixture run confirmed an authenticated CDN hit after deletion. Preserve that evidence. Staging now has the reviewed cutover in `supabase/proposals/202612030004_private_pdf_delivery.sql`. It required an empty legacy pilot bucket and installed a restrictive policy denying direct anonymous and authenticated Storage access to that bucket. Run `python3 -m evaluation.private_pdf_cutover` to verify the hosted schema and grants. The Management SQL path does not update the Supabase CLI migration ledger. The verification does not establish invalidation of previously cached legacy URLs.

Run `python -m evaluation.private_pdf_delivery_acceptance` in the locked development environment. It prompts locally for the staging publishable key and existing temporary backend key, then runs the actual FastAPI router against real Supabase users and byte RPCs. No S3 key or new project is needed. The runner uses generated PDFs and does not parse them. Exact citation binding and end-to-end document ingestion remain separate checks.

The same-origin staging web app requires the reviewed `202612030006_private_pdf_catalogue.sql` proposal before connecting to Supabase. Use the existing staging configuration and set `RPN_CLOUD_WEB_ORIGIN` to the exact HTTPS staging origin. Run `uvicorn navigator.cloud_web:staging_app --factory` behind its staging TLS endpoint. Browser sessions are process-local and expire after 15 minutes. Workspaces, preferences, and listed PDF records are persistent. Publishable and backend credentials are configured only in the server environment. Keep arbitrary upload routes disabled until parser confinement is verified. Use the separate Auth Admin acceptance runner for disposable provisioning.

### Use existing fixture accounts

In **Authentication → Users**, provision two disposable, confirmed email/password test users with unique passwords. Keep public and anonymous signup disabled. Set these values in your **local staging shell**. The publishable key is the `sb_publishable_…` value from the staging project's **API Keys** page. Do not use the secret key or the service-role key. Never configure these values on the existing Render service during this stage.

```bash
export RPN_STAGING_SUPABASE_URL='https://YOUR_PROJECT_REF.supabase.co'
read -r -s -p 'Staging publishable key: ' RPN_STAGING_SUPABASE_PUBLISHABLE_KEY
printf '\n'
export RPN_STAGING_SUPABASE_PUBLISHABLE_KEY
python -m evaluation.supabase_staging catalogue
```

Use the repository's locked Python environment for this command. The script prompts for the two user passwords without echoing them. It lists persistent workspaces, creates an isolated fixture for each account if absent, and checks that account B cannot update account A's workspace. It displays only the two workspace IDs.

After the catalogue test passes, enroll workspace A in the SQL Editor. Substitute its displayed UUID.

```sql
insert into rpn_cloud.pdf_staging_enrollments
    (workspace_id, enrollment_slot, uploads_enabled)
values ('WORKSPACE_A_UUID', 1, true);
```

Run `python -m evaluation.supabase_staging storage` in the same shell. It uses the two existing fixture workspaces, uploads one generated PDF to an unused fixed slot, verifies exact owner download, checks that account B and unauthenticated public access are denied, and removes the fixture through the Storage API. It refuses to overwrite an existing slot. Each enrolled workspace can hold four staged PDFs of at most 2 MiB, and this pilot allows two enrolled workspaces in total. A PDF content type, signature or successful upload does not establish safe parsing. No hosted parser reads these objects.

To stop uploads, set `uploads_enabled` to false for that enrollment in the SQL Editor. Owner downloads and deletion still work. Keep the enrollment in place until all requests have drained and the Storage dashboard confirms its prefix has no remaining objects. Remove objects through Storage before removing the enrollment or fixture account. The enrollment foreign key blocks workspace removal while it is present. [Storage access control](https://supabase.com/docs/guides/storage/security/access-control)

## Release boundary

Passing the smoke checks confirms signed-user workspace isolation and private object storage on the dedicated Supabase project. It does not authorize arbitrary uploads into Render. Parser confinement on the deployment host, durable ingest coordination, coordinated deletion of parsed evidence and private objects, and application Auth integration remain separate release checks. Do not add staging secrets or change the Render deployment before those checks pass.

The catalogue, evidence and quota follow-ups are applied to staging. Verify with `python3 -m evaluation.private_pdf_followups`. The separate Auth Admin acceptance runner accepts `RPN_STAGING_PDFIUM_INTERPRETER` as the absolute path to the reviewed local PDFium worker interpreter. It checks real Auth, PDF source binding, exact citation lookup and evidence cleanup. Keys are still entered only at the hidden prompts. The app's `RPN_CLOUD_DISCOVERY_ENABLED=1` allows consent-gated metadata searches through Crossref and arXiv. Its in-process limit is 50 uncached searches per day and 10 per account. Enable `RPN_CLOUD_LEXICAL_ENABLED=1` only after the indexed retrieval proposal is applied.

Queue and lexical migrations are now available on the existing staging project. Verify with `python3 -m evaluation.private_pdf_pipeline`. Run `python -m evaluation.private_pdf_delivery_acceptance` with `RPN_STAGING_PDFIUM_INTERPRETER` set to the absolute reviewed local interpreter to exercise the whole fixture lifecycle, including real Auth, a duplicate submission, durable job status, exact lexical evidence, confined PNG rendering, denied cross-account access and cleanup. It prompts once for each staging API key and does not persist either.

For the staging web app, `RPN_CLOUD_INGESTION_STATUS_ENABLED=1` exposes the authenticated queue status. Supplying `RPN_STAGING_APPROVED_PDF_SHA256` and `RPN_STAGING_PDFIUM_INTERPRETER` enables that one approved fixture and runs one bounded parser worker. Leave the hash unset for status-only operation. Configure `RPN_CLOUD_LEXICAL_ENABLED=1` to expose indexed search and supply the interpreter for highlight rendering. Previously cached legacy CDN links remain outside the verified revocation path.
