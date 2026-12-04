"""Apply the pinned backend PDF proposal only to the existing staging project."""

import argparse
import hashlib

from evaluation.supabase_migrations import (
    PRESENT, SQL_DIR, VERSIONS, StagingError, migration_state, query, token_from_file,
)

REVIEWED_SHA256 = "1263155eb7afd8aa2ea4124caf24439377f2c369594ae256771d55c1624ff573"
ABSENT = {
    "tables_present": 0, "rpcs_present": 0, "rpc_grants_verified": False,
    "storage_policies_present": 0, "browser_storage_blocked": False,
    "private_table_verified": False, "legacy_bucket_objects": 0,
}
READY = {
    "tables_present": 1, "rpcs_present": 4, "rpc_grants_verified": True,
    "storage_policies_present": 1, "browser_storage_blocked": True,
    "private_table_verified": True, "legacy_bucket_objects": 0,
}


def cutover(send, *, apply=False):
    def check(filename):
        return send((SQL_DIR / "checks" / filename).read_text(encoding="utf-8"), read_only=True)

    if migration_state(check("staging_migration_status.sql")) != ([PRESENT] * len(VERSIONS), True):
        raise StagingError("The staging prerequisites are not ready.")
    state = check("private_pdf_cutover.sql")
    if state == [READY]:
        print("Private PDF schema and access controls verified.")
        return
    if state != [ABSENT]:
        raise StagingError("The cutover is partial, inconsistent, or the legacy bucket is not empty.")
    print("Private PDF cutover pending. Legacy bucket is empty.", flush=True)
    if not apply:
        return
    data = (SQL_DIR / "proposals" / "202612030004_private_pdf_delivery.sql").read_bytes()
    if hashlib.sha256(data).hexdigest() != REVIEWED_SHA256:
        raise StagingError("The reviewed proposal checksum did not match.")
    send(data.decode(), read_only=False)
    if check("private_pdf_cutover.sql") != [READY]:
        raise StagingError("The proposal ran but its hosted access controls could not be verified.")
    print("Private PDF cutover applied and access controls verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        token = token_from_file()
        cutover(lambda sql, **options: query(token, sql, **options), apply=args.apply)
    except (StagingError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
