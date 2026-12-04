# Authenticated production acceptance

Trusted local mode is a loopback deployment. The disposable TLS proxy and backup tests establish application behavior under exercised conditions. Record the intended host, versions, check owner, evidence and decision for the actual production deployment.

| Area | Intended-host acceptance check |
| --- | --- |
| Host and runtime | Record the supported Linux distribution and kernel, Landlock ABI, libseccomp, container runtime and image digest. Check native OS and image advisories alongside the pinned Python audit. |
| Worker containment | Verify fail-closed startup and run confined ingestion and rendering. Confirm non-root UID, no added capabilities, no-new-privileges, read-only image filesystem, bounded temporary storage, CPU, memory and job timeouts. |
| TLS and proxy | Verify certificate trust, hostname, renewal and HTTPS redirect policy. Preserve the configured host and scheme at the proxy. Strip inbound forwarded headers and trust only the known proxy peers. Exercise restart and fail-closed configuration. |
| Browser protection | Verify secure HttpOnly Strict cookies, invalid/expired sessions, logout, CSRF and origin validation behind the actual proxy. |
| Network and isolation | Keep the app listener and corpus storage private. Check host allowlisting, proxy request limits, and mixed-user isolation for documents, jobs, reports and direct figure preview paths. |
| Storage and secrets | Verify registry and corpus ownership, restrictive permissions, backup location and separation of protected backend provider settings. Review logs for credentials and confidential research content. |
| Recovery | On disposable data, stop writers, copy both workspace corpora, interrupt and retry the restore, run SQLite integrity and foreign-key checks, verify citations, jobs and report versions, and confirm revoked sessions. Record elapsed recovery time. |
| Operations | Monitor readiness, proxy errors, disk, queue age, memory and provider budgets. Test alerts and define a dependency and image update cadence with rollback evidence. |

Pending operator acceptance on the intended host. See [security verification](SECURITY_AUDIT.md) and [release decisions](RELEASE_ACCEPTANCE.md).
