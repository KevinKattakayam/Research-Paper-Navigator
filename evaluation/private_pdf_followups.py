"""Apply the reviewed quota, catalogue and evidence proposals to staging."""

import argparse
import hashlib

from evaluation.private_pdf_cutover import READY
from evaluation.supabase_migrations import SQL_DIR, StagingError, query, token_from_file

PROPOSALS = (
    ("202612030005_private_pdf_account_quota", "d95c3984b2832a29f6bb485b93e9adedcfc7f38f41e35efac238fb00d200972b"),
    ("202612030006_private_pdf_catalogue", "c3930ffa2d1af81b8ab26cb4af645c26f31a5d7c732e4318827df24b984507fc"),
    ("202612030007_private_pdf_evidence", "0ac00f0b5a7699fb1aec9153078a27824e550acb8a1ac89392aaa43c7575d26f"),
)


def status(send):
    rows = send((SQL_DIR / "checks/private_pdf_followups.sql").read_text(), read_only=True)
    if not isinstance(rows, list) or len(rows) != 1:
        raise StagingError("Unexpected follow-up audit response.")
    row = rows[0]
    if not row["rpc_safe"] or not row["quota_size_read_allowed"]:
        raise StagingError("Backend privileges or database size checks were not verified.")
    evidence = row["evidence_functions"], row["evidence_column"], row["evidence_trigger"]
    if row["catalogue_functions"] not in (0, 2) or evidence not in ((0, 0, 0), (1, 1, 1)):
        raise StagingError("Partial follow-up migration state.")
    states = (row["quota_present"], row["catalogue_functions"] == 2, evidence == (1, 1, 1))
    if tuple(sorted(states, reverse=True)) != states:
        raise StagingError("Follow-up migrations are out of order.")
    return states


def apply_followups(send, *, write):
    cutover = (SQL_DIR / "checks/private_pdf_cutover.sql").read_text()
    if send(cutover, read_only=True) != [READY]:
        raise StagingError("The hosted PDF delivery foundation was not verified.")
    state = status(send)
    for (name, _), present in zip(PROPOSALS, state, strict=True):
        print(f"{name}: {'verified' if present else 'pending'}", flush=True)
    if not write:
        return
    texts = []
    for name, digest in PROPOSALS:
        sql = (SQL_DIR / "proposals" / f"{name}.sql").read_bytes()
        if hashlib.sha256(sql).hexdigest() != digest:
            raise StagingError(f"Reviewed migration checksum mismatch: {name}")
        texts.append(sql.decode())
    for i, (pending, sql) in enumerate(zip((not applied for applied in state), texts, strict=True)):
        if pending:
            send(sql, read_only=False)
            if status(send) != tuple(index <= i for index in range(len(PROPOSALS))):
                raise StagingError("Follow-up postflight did not match the expected migration state.")
            print(f"{PROPOSALS[i][0]}: applied and verified", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        token = token_from_file()
        apply_followups(lambda sql, **options: query(token, sql, **options), write=args.apply)
    except (StagingError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f"Follow-up cutover stopped: {error}\n")


if __name__ == "__main__":
    main()
