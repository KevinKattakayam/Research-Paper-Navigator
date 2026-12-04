"""Verify or apply the two reviewed PDF pipeline migrations on the existing staging project."""

import argparse
import hashlib

from evaluation.private_pdf_followups import apply_followups, status
from evaluation.supabase_migrations import SQL_DIR, StagingError, query, token_from_file

PROPOSALS = (
    ("202612030008_private_pdf_ingestion", "131d9886741bf9122ff6c9d428f0c0bfc3ca467fdc0bcc3a3a222500efbdb427"),
    ("202612030009_cloud_lexical_evidence", "0a92872ba4db1a8b7a570500792671c7433c957f4a22350e75bfc36a2b2241b0"),
)


def pipeline_state(send):
    rows = send((SQL_DIR / "checks/private_pdf_pipeline.sql").read_text(), read_only=True)
    if not isinstance(rows, list) or len(rows) != 1 or not rows[0].get("rpc_safe"):
        raise StagingError("Pipeline audit returned an invalid or unsafe state.")
    row = rows[0]
    ingestion = tuple(row[name] for name in ("ingestion_rpcs", "queue_tables", "cleanup_triggers", "queue_protected"))
    lexical = row["lexical_rpcs"], row["lexical_indexes"]
    if ingestion not in ((0, 0, 0, False), (4, 1, 1, True)) or lexical not in ((0, 0), (1, 1)):
        raise StagingError("Partial pipeline schema. Stop before applying migrations.")
    state = ingestion == (4, 1, 1, True), lexical == (1, 1)
    if state == (False, True):
        raise StagingError("Pipeline migrations are out of order.")
    return state


def execute(send, *, write):
    apply_followups(send, write=False)
    if status(send) != (True, True, True):
        raise StagingError("The three staging follow-ups must be applied first.")
    state = pipeline_state(send)
    for (name, _), present in zip(PROPOSALS, state, strict=True):
        print(f"{name}: {'verified' if present else 'pending'}", flush=True)
    if not write:
        return
    files = []
    for name, digest in PROPOSALS:
        contents = (SQL_DIR / "proposals" / f"{name}.sql").read_bytes()
        if hashlib.sha256(contents).hexdigest() != digest:
            raise StagingError(f"Reviewed migration checksum mismatch: {name}")
        files.append(contents.decode())
    for index, (present, sql) in enumerate(zip(state, files, strict=True)):
        if not present:
            send(sql, read_only=False)
            if pipeline_state(send) != tuple(position <= index for position in range(len(files))):
                raise StagingError("Pipeline postflight did not match the expected migration state.")
            print(f"{PROPOSALS[index][0]}: applied and verified", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        token = token_from_file()
        execute(lambda sql, **options: query(token, sql, **options), write=args.apply)
    except (StagingError, OSError, KeyError, TypeError) as error:
        parser.exit(1, f"Pipeline cutover stopped: {error}\n")


if __name__ == "__main__":
    main()
