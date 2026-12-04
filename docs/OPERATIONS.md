# Operations and recovery

## Local corpus backup and restore

Stop the application so its ingestion and workflow coordinators release their locks. Keep backups in a private directory owned by the service account. The corpus file includes original PDFs, source regions, indexes, jobs and report data.

```bash
install -d -m 700 "$BACKUP_DIR"
.venv/bin/python -m navigator.backup .rpn-data/corpus.sqlite3 "$BACKUP_DIR/corpus.sqlite3"
install -d -m 700 "$RECOVERY_DIR"
.venv/bin/python -m navigator.backup "$BACKUP_DIR/corpus.sqlite3" "$RECOVERY_DIR/corpus.sqlite3"
RPN_DATABASE_PATH="$RECOVERY_DIR/corpus.sqlite3" .venv/bin/python -m uvicorn \
  navigator.api:app --host 127.0.0.1 --port 8000 --no-access-log --limit-concurrency 24
```

The copy command uses SQLite's backup API with checks before and after copying. It refuses to overwrite a target or copy a corpus whose worker locks are held. A restore to a new directory preserves both the original and backup. Check readiness, attach the intended paper corpus, and open a known report and its source citations before switching. Routine offline tests exercise this path using a generated PDF, a persisted report and actual highlighted source rendering.

## Authenticated deployment

Stop the entire service before taking a coordinated copy of the private account registry and all registered workspace databases. Use a private parent directory owned by the service account. Each destination root must be new.

```bash
.venv/bin/python -m navigator.backup --authenticated "$RPN_AUTH_ROOT" "$BACKUP_DIR/auth-snapshot"
.venv/bin/python -m navigator.backup --authenticated "$BACKUP_DIR/auth-snapshot" "$RECOVERY_DIR/auth-restored"
```

Copies retain role assignments and workspace data and omit active sessions. Back up server configuration separately in a secrets manager. Provider configuration remains outside SQLite. Start a staging service against the restored root and validate membership, workspace selection, readiness and a known citation before switching traffic. The fixture restored a workspace to a new registry and verified owner access, outsider denial and rejection of the old session. Production TLS infrastructure and actual production recovery remain outside fixture coverage.


## Upgrade and rollback

Record the old image tag and schema, stop the service, take the backup and start the new version against a separate test copy first. This release migrates schema 17 corpus files transactionally to 18. Downgrading an already migrated file is unsupported. To roll back, start the previous image against the preserved pre-upgrade backup and retain the upgraded file for review. SQLite integrity, foreign-key checks and supported citation reads should pass before switching traffic.

## Deployment security

The local image runs as UID 10001 and Compose publishes only on loopback. For authenticated service, use a dedicated HTTPS origin, a private backend listener, and explicit trusted proxy IP addresses. Preserve the original Host and HTTPS scheme at the proxy. Use appropriately protected storage and backups for both the corpus and account registry. Restrict who can provision accounts and external providers. Configure lockfile updates and native package reviews in release operations.

Ingestion workers recover interrupted local jobs within their attempt limit. Workflows resume from saved checkpoints and recheck actor permissions. An interrupted external request with a persisted reservation is left for review and does not replay automatically. Check `/healthz`, `/readyz`, queue states and the documented migration version when investigating a deployment issue. [Security audit](SECURITY_AUDIT.md)

### PDF host requirements

Use Linux with Landlock ABI 4 or newer and libseccomp 2. On a native Debian or Ubuntu host, provide the `libseccomp2` runtime package. The pinned Docker base was verified with libseccomp available. Docker uses the host kernel, so the container runtime must allow the Landlock operations. Startup requires a successful confinement probe. The optional OCR configuration has not been requalified under the new worker policy.
