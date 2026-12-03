# Repository privacy audit

## Read-only findings

The scan covered local history reachable through refs and reflogs at `e0eb696`. The read-only Chroma probe used SQLite immutable mode. Output included counts only. Source excerpts, metadata values, identities, credentials and vector contents were excluded from the output.

| Finding | Observed evidence | Decision |
| --- | --- | --- |
| Legacy source excerpts | `chromadb/chroma.sqlite3` is 888,832 bytes and contains one collection, 129 stored embedding records and 129 stored source-text rows. The longest stored excerpt is 1,876 characters. | Treat the database as data-bearing and keep it out of release artifacts. |
| Legacy metadata and privacy | 258 additional embedding metadata rows and one string containing an email-shaped value. No identity, confidentiality classification or redistribution permission could be confirmed from this audit. | Review provenance and redistribution rights before making a public package containing these files. |
| Legacy vectors | Four binary index files total 16,800,100 bytes. Their corresponding SQLite index records contain text and metadata. The audit did not decode binary vectors. | Treat the index as potentially private research material. V2 uses its own SQLite corpus and does not need these files. |
| Tracked credential-shaped content | 469 distinct text blobs were checked for common access-key, provider-token, private-key-header and password-bearing URL patterns. Zero blobs matched. The scan excluded 22 binary blobs and one blob above 2 MiB. | Results are bounded to those signatures and text blobs. Encoded secrets, uncommon credentials and binary contents remain outside the scanner's evidence. |
| Tracked artifact paths and history identity | 492 unique historical blobs, four generic binary extensions, one database extension, no recorded PDF or model-weight extensions. Commit metadata contains two distinct email-shaped identities. | Preserve identities and historical records until the owner authorizes any remediation. File extensions alone do not establish content or licensing. |

## Reproduce

```bash
env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 45 python3 scripts/audit_repository_privacy.py
```

The scanner neither edits history nor visits remote services. Its path classification uses Git's object listing and is conservative when the same blob appears under several paths. The production image copies only `navigator/` and the runtime lockfile. The database directory and the legacy artifacts are excluded from the Docker build context.

## Remediation decisions

- Keep the documented trusted-local and authenticated V2 deployments separate from the historical Chroma corpus. The ignore rules cover private workspace stores, PDFs, common database files and model artifacts.
- If the owner authorizes delisting the legacy artifacts, first retain a protected local copy. Remove the entries from the current Git index while keeping their files on disk. Existing commits would still contain the old records.
- Removing legacy data from published history would require explicit approval, coordination with anyone who holds a clone or fork, and separate approval for any rewritten-history push. Previously distributed copies would require separate handling.
- If a verified credential is found in a later review, follow its issuer's incident response and rotation procedures with the account owner's approval. This audit did not revoke or rotate anything.

Public redistribution clearance for the inherited Chroma artifacts remains open.
