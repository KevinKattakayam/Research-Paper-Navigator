"""Check or apply the reviewed consented-vector proposal to the existing Supabase project."""

import argparse
import hashlib
import json

from evaluation.supabase_migrations import SQL_DIR, StagingError, query, token_from_file

PROPOSAL = "202612030020_consent_scoped_workspace_vectors.sql"
DIGEST = "5115edae810869815b91f03b8b396053a940d8c6e8df35d576c8e6193e0ba059"
MAX_DATABASE_BYTES = 200_000_000
MAX_VECTOR_STORAGE_BYTES = 32 * 1024 * 1024


def status(send):
    sql = (SQL_DIR / "checks" / "cloud_workspace_vectors.sql").read_text()
    rows = send(sql, read_only=True)
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise StagingError("Unexpected vector preflight response.")
    row = rows[0]
    shape = (row.get("consent_columns"), row.get("installed_functions"), row.get("consent_constraint"))
    if shape not in ((0, 0, False), (2, 2, True)):
        raise StagingError("Partial vector migration detected. Review the schema before retrying.")
    for field, ceiling in (("database_bytes", MAX_DATABASE_BYTES),
                           ("vector_storage_bytes", MAX_VECTOR_STORAGE_BYTES)):
        if type(row.get(field)) is not int or not 0 < row[field] < ceiling:
            raise StagingError(f"Vector migration headroom check failed for {field}.")
    if not all(row.get(field) is True for field in ("forced_rls", "prerequisites_present", "restricted_access")):
        raise StagingError("Vector migration prerequisite or access check failed.")
    return row | {"migration": "installed" if shape[0] else "pending"}


def migrate(send, *, apply=False):
    before = status(send)
    if not apply or before["migration"] == "installed":
        return before
    raw = (SQL_DIR / "proposals" / PROPOSAL).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise StagingError("Proposal 020 checksum differs from the reviewed migration.")
    sql = raw.decode().replace("begin;", "begin;\nset local lock_timeout = '3s';\n"
                               "set local statement_timeout = '15s';", 1)
    send(sql, read_only=False)
    after = status(send)
    if after["migration"] != "installed":
        raise StagingError("Proposal 020 did not pass postflight.")
    return after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        token = token_from_file()
        result = migrate(lambda sql, **options: query(token, sql, **options), apply=args.apply)
        print(json.dumps(result, indent=2))
    except OSError:
        parser.exit(1, "The protected staging Management token or migration file is unavailable.\n")
    except StagingError as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
