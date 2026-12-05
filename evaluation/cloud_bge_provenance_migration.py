"""Preflight or apply exact citation-ID reporting for the existing BGE index."""

import argparse
import hashlib
import json

from evaluation.supabase_migrations import SQL_DIR, StagingError, query, token_from_file

PROPOSAL = "202612030027_cloud_bge_index_provenance.sql"
DIGEST = "de9313b6816764bdaa86694ec5588b1f10c16b7be55becd9bdd72f0a44f19391"
MAX_DATABASE_BYTES = 200_000_000
MAX_VECTOR_STORAGE_BYTES = 32 * 1024 * 1024


def status(send):
    rows = send((SQL_DIR / "checks" / "cloud_bge_index_provenance.sql").read_text(encoding="utf-8"),
                read_only=True)
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise StagingError("Unexpected BGE index-provenance preflight response.")
    row = rows[0]
    flags = tuple(row.get(field) for field in (
        "rls_enabled", "forced_rls", "base_function_present", "service_role_execute",
        "authenticated_denied", "anon_denied", "vector_table_present",
    ))
    if flags != (True, True, True, True, True, True, True):
        raise StagingError("BGE index prerequisites or private RPC grants differ from the reviewed schema.")
    if type(row.get("exact_index_ids_present")) is not bool:
        raise StagingError("Unexpected exact index-ID preflight result.")
    for field, ceiling in (("database_bytes", MAX_DATABASE_BYTES),
                           ("vector_storage_bytes", MAX_VECTOR_STORAGE_BYTES)):
        if type(row.get(field)) is not int or not 0 < row[field] < ceiling:
            raise StagingError(f"BGE migration headroom check failed for {field}.")
    return row | {"migration": "installed" if row["exact_index_ids_present"] else "pending"}


def migrate(send, *, apply=False):
    before = status(send)
    if not apply or before["migration"] == "installed":
        return before
    raw = (SQL_DIR / "proposals" / PROPOSAL).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise StagingError("BGE index-provenance proposal checksum differs from the reviewed file.")
    sql = raw.decode("utf-8").replace(
        "begin;", "begin;\nset local lock_timeout = '3s';\nset local statement_timeout = '15s';", 1,
    )
    send(sql, read_only=False)
    after = status(send)
    if after["migration"] != "installed":
        raise StagingError("BGE index-provenance migration failed postflight.")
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
