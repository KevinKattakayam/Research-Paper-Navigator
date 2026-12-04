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

## Release archive review

A repeat read-only scan at `5bcc89f` inspected 520 distinct text blobs. No tracked text matched the bounded credential patterns. The Chroma counts remain 129 excerpts and 129 associated embedding IDs. Those IDs identify Chroma records. They do not establish a mapping to publications with verified redistribution rights. The current demonstration screenshot comes from generated fixture PDFs. The eight inherited files under `figures/` have no verified redistribution record in this audit.

The only code paths referencing the legacy store are in `src/rag_pipeline.py`. They construct or explicitly clear a legacy collection. The V2 package, Docker image and test fixtures use a separate corpus and can start independently.

Git archive now excludes `chromadb/` and `figures/` using the tracked attributes. This is an archive hygiene measure. Clones, checkout archives that ignore attributes, and existing Git objects still require separate review. Public redistribution remains blocked.

### Local delisting, after approval

Stop legacy writers first. Make a protected copy in a new private directory outside the checkout, and verify its checksums. After explicit approval, use the following from the repository root:

```bash
git rm --cached -r -- chromadb
git diff --cached --stat
git commit -m 'Stop tracking the generated legacy research index'
```

These index changes would leave local files and historical commits intact. If the inherited figures also require delisting, review and approve those paths separately.

### History remediation, after separate approval

Preserve an offline backup and inventory the published branches, tags, clones and forks. In a separately approved disposable clone, run `git filter-repo --path chromadb/ --invert-paths` and repeat the aggregate scan before considering any publication action. Include `--path figures/` only if those files are separately approved for removal. The repository owner controls any rewritten-history publication and downstream coordination. Previously distributed copies require separate handling.

## Strategy A — history-free source package

Prepare a disposable directory with mode 0700 and extract only the reviewed package paths from the verified commit. Keep the Git repository and its local legacy data intact.

```bash
package=$(mktemp -d -t rpn-reviewed-source-XXXXXXXX)
git archive HEAD -- .dockerignore .env.example .gitattributes .github .gitignore \
  AGENTS.md Dockerfile README.md docker-compose.yml docs evaluation navigator \
  requirements.lock requirements-dev.lock requirements.txt scripts src tests \
  | tar -xf - -C "$package"
python3 scripts/audit_repository_privacy.py --export "$package"
```

The scan reports only counts. It rejects inherited artifact directories, Git metadata, private environment files, PDFs, database and model extension matches, symbolic links, large unreviewed files, unexpected binaries and common credential signatures. The documented Chromium screenshot is the sole known binary demonstration asset in this package. Pattern checks are bounded and do not establish legal rights or absence of every kind of secret. Installation uses the pinned V2 dependency file and standard README instructions from the extracted directory. Preserve source notices and upstream attribution. Publication or creation of a new remote repository requires separate authorization and a licensing decision.

## Strategy B — coordinate existing history remediation

`git log --all --full-history --oneline -- chromadb figures` identifies `0adfe85` as the introducing commit in the inspected history. The affected trees are `chromadb/` and `figures/`. Follow the offline mirror and approved path-removal procedure above. After a separately authorized cleanup in a disposable mirror, compare all expected refs and verify both `git log --all -- chromadb figures` and `git rev-list --objects --all` for the affected paths before publishing. Prepare an old-to-new ref map for branch owners and CI, and arrange for collaborators to obtain clean copies. A rewritten branch changes descendant commit IDs and can invalidate signed tags and links. Existing clones, forks, release assets, reflogs and server caches may still hold historical objects. No repository rewriting or remote action took place.

The first source-package scan refused ten inherited bytecode files in `src/__pycache__/`. The corrected archive excludes that directory through `.gitattributes`. The tracked legacy source files and historical records remain intact.

The corrected source archive at application commit `66de785` passed the bounded scan of 145 text files. It installed its pinned dependencies and started independently as UID 10001 in Compose. The fixture citation survived a schema 17-to-18 upgrade in a disposable volume. This earlier archive was a private candidate; the current authorized branch is described below. The historical repository and redistribution decision remain separate. [Validation](VALIDATION_LOG.md)

## Source candidate content review

The distribution manifest can be generated beside the extracted directory with `python3 scripts/source_manifest.py "$package" > "$manifest"`. Compare both its per-file SHA-256 hashes and the final archive checksum before any release. The archive excludes the raw SciFact rankings and per-passage publisher result file, plus the publisher-anchor scripts that contain excerpts. Authored regression fixtures, aggregate findings, original citations, source, lockfiles, Docker settings and the generated-fixture screenshot remain in the source candidate. Run the bounded archive scan before manifesting and check the unpacked tree's binary types separately. PyMuPDF license terms and project-wide publication authority still need owner review before distribution. [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)

## GitHub publication decision

The current origin is the existing public GitHub repository. Its default branch is `main` at `0adfe85cef67374001efdd471d921416562a9ca4`. The requested `development/research-intelligence-v2` ref did not exist remotely. At audit start, `1db72a3` was 72 commits ahead of `origin/main` with no divergent upstream commits.

A branch push would publish the inherited paths on a second public ref and add outgoing publisher-anchor scripts and raw evaluation results. The inherited Chroma database and four binary indexes remain reachable from `0adfe85`, alongside eight images with unresolved rights. The database contains 129 source excerpts, 129 associated embedding records and one metadata value with an email shape. The two raw publisher-result JSON files, the SciFact raw results, and their excluded publisher anchor scripts remain outside the reviewed distribution set. Git archive exclusions do not affect a branch push. Public synchronization was stopped.

A repeat history scan checked 934 text blobs, excluded 24 binaries and one large blob, and found no matches for its narrow credential patterns. Gitleaks reported two generic-key matches. Review confirmed a synthetic JWT used by a Python transport test and a session claim used in a PostgreSQL negative test. The changed and untracked candidate files passed a separate redacted Gitleaks directory scan. Scans do not establish redistribution rights or cover unknown credential patterns and encoded binary contents. Author and committer identities were counted without printing values.

The checkout has no project license. Preserve upstream notices for dependency or image redistribution. PyMuPDF/MuPDF are distributed under AGPL or a commercial agreement. The hosted pypdfium2/PDFium wheels include BSD, Apache and bundled component notices. Review the specific distribution obligations and approve any rights remediation before publishing. [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) · [pypdfium2 licensing](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing)

The portfolio screenshots were inspected as images and reduced to WebP. They use public entry pages and a disposable workspace with authored paper text and mocked discovery. The source scanner records exact hashes for the reviewed images. No repository visibility, license, remote ref or inherited local data was changed.

### Development checkout disposition

The audit reviewed both deployment build paths, the local scientific engine, and the SQL migrations and proposals. Historical demo entry points and fixtures are preserved separately from production. The production account image and the newer research desk are distinct release profiles. Dependency metadata for the Python lockfiles predominantly reported MIT, BSD, Apache or PSF terms, with PyMuPDF subject to the upstream terms above. This is a dependency notice inventory rather than a legal clearance.

The disposable PostgreSQL suite covers migrations `001`–`003` and proposals through `019`. The last hosted rollout installed proposal `019` for read-only source selection and reporting. The repository still uses numbered proposals and recorded postflight checks for the existing managed database. An isolated test replay does not establish equivalent production privileges or verify a rollout to another database. The current hosted acceptance gaps are tracked in the [implementation map](HOSTED_RESEARCH_IMPLEMENTATION_MAP.md).

## Authorized history-free source publication

The owner authorized a separate source-only branch in the existing repository. The reviewed package is the exact approved source export from the verified development tree, with no `.git` directory or parent history. It excludes the legacy Chroma database and indexes, unverified legacy figures, private PDFs, publisher-anchor excerpts, source-derived raw evaluation artifacts, generated caches, credentials, and local databases. The package scan pins approved screenshot hashes. A parentless root commit on `release/research-intelligence-v2` keeps excluded development ancestry unreachable from this branch. This does not remove or clear the historical content on `main` or other existing refs, and it does not grant a project license.

The history-free package was independently scanned and verified before publication. See the publication branch commit and the validation record for its exact source manifest, test results, and remote post-push hash.


### Source-only branch review

The owner authorized a history-free source branch in the existing repository. `release/research-intelligence-v2` starts with a parentless root commit generated from the reviewed 282-file source package at local commit `00b0351`, plus accurate publication status and validation notes. It excludes inherited ChromaDB data and figures, PDFs, raw paper-derived evaluation results, publisher-anchor scripts, generated caches, and credentials. The README directs users to this branch and does not grant a project license. The package scanner and binary inventory were rerun on a fresh extraction; approved screenshots match pinned hashes.

The existing public `main` still points to `0adfe85cef67374001efdd471d921416562a9ca4`, which contains the inherited Chroma database, 129 source excerpts, four vector index files and eight figures with unresolved redistribution rights. Publishing a clean branch does not remediate those existing refs. No history rewrite or default-branch change is authorized.
