"""Preflight or apply the reviewed persistent conversation proposal to staging."""

import argparse
import hashlib
import json

from evaluation.cloud_vector_migration import MAX_DATABASE_BYTES, status as vector_status
from evaluation.supabase_migrations import SQL_DIR, StagingError, query, token_from_file

PROPOSAL = "202612030021_cloud_research_conversations.sql"
DIGEST = "fb067ca0f9d04f626cbba577ed0d23960fbc0759736b31e8330a8058ac88dd4a"
MAX_CONVERSATION_BYTES = 32 * 1024 * 1024
SHAPE_FIELDS = (
    "table_present", "forced_rls", "owner_restricted", "deletion_trigger",
    "all_functions_present", "function_grants_restricted", "table_grants_restricted",
)


def status(send):
    vectors = vector_status(send)
    if vectors.get("migration") != "installed":
        raise StagingError("Migration 020 must pass its hosted postflight before proposal 021.")
    rows = send((SQL_DIR / "checks" / "cloud_research_conversations.sql").read_text(), read_only=True)
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise StagingError("Unexpected conversation preflight response.")
    row = rows[0]
    flags = tuple(row.get(field) for field in SHAPE_FIELDS)
    if any(type(flag) is not bool for flag in flags):
        raise StagingError("Unexpected conversation schema state.")
    if flags not in (tuple(False for _ in SHAPE_FIELDS), tuple(True for _ in SHAPE_FIELDS)):
        raise StagingError("Partial conversation migration detected. Reconcile manually before retrying.")
    if type(row.get("database_bytes")) is not int or not 0 < row["database_bytes"] < MAX_DATABASE_BYTES:
        raise StagingError("Conversation migration headroom check failed for database_bytes.")
    if (type(row.get("conversation_storage_bytes")) is not int
            or not 0 <= row["conversation_storage_bytes"] < MAX_CONVERSATION_BYTES):
        raise StagingError("Conversation migration headroom check failed for conversation_storage_bytes.")
    if row.get("vector_migration_020_present") is not True:
        raise StagingError("Migration 020 is incomplete or its vector functions are unavailable.")
    if row.get("prerequisites_present") is not True:
        raise StagingError("The authenticated workspace, passage, or session prerequisites are missing.")
    if type(row.get("estimated_stored_turns")) is not int or row["estimated_stored_turns"] < 0:
        raise StagingError("Unexpected conversation row estimate.")
    return row | {"migration": "installed" if flags[0] else "pending",
                  "vector_migration_020": "installed"}


def migrate(send, *, apply=False):
    before = status(send)
    if not apply or before["migration"] == "installed":
        return before
    raw = (SQL_DIR / "proposals" / PROPOSAL).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise StagingError("Proposal 021 checksum differs from the reviewed migration.")
    sql = raw.decode("utf-8").replace(
        "begin;", "begin;\nset local lock_timeout = '3s';\nset local statement_timeout = '15s';", 1,
    )
    send(sql, read_only=False)
    after = status(send)
    if after["migration"] != "installed":
        raise StagingError("Proposal 021 did not pass hosted postflight.")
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
