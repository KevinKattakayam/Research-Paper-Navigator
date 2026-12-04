"""Check or apply the two pinned capacity proposals to the existing Supabase project."""

import argparse
import hashlib
import json

from evaluation.supabase_migrations import SQL_DIR, StagingError, query, token_from_file

PROPOSALS = {
    "202612030016_cloud_pdf_capacity": "15910d752c9f9649a43385974df91d97d94701640cd0496c6986a3537b7ac687",
    "202612030017_cloud_pdf_evidence_capacity": "7bf446fd3dc72c7f48f46a3ef72c8d6afd42b56f96407619a0c6ed99deaeeed7",
}
CHECK = """
select pg_database_size(current_database()) as database_bytes,
    (select count(*) from rpn_cloud.private_pdf_jobs where state in ('queued','processing')) as pending_jobs,
    (select relrowsecurity and relforcerowsecurity from pg_class
        where oid = 'rpn_cloud.private_pdfs'::regclass) as forced_rls,
    not has_function_privilege('authenticated','public.rpn_private_pdf_read(uuid,uuid,uuid,uuid)','execute')
        and not has_function_privilege('anon','public.rpn_enqueue_private_pdf(uuid,uuid,uuid,text)','execute')
        and not has_function_privilege('authenticated','public.rpn_publish_private_pdf_evidence(uuid,uuid,uuid,uuid,jsonb)','execute')
        as rpc_isolation,
    (select pg_get_constraintdef(oid) from pg_constraint where conrelid = 'rpn_cloud.private_pdfs'::regclass
        and conname = 'private_pdfs_check') like '%10485760%' as expanded_bytes,
    pg_get_functiondef('public.rpn_publish_private_pdf_evidence(uuid,uuid,uuid,uuid,jsonb)'::regprocedure)
        like '%between 1 and 1600%' as expanded_evidence
"""


def state(token):
    rows = query(token, CHECK, read_only=True)
    if len(rows) != 1 or not isinstance(rows[0], dict):
        raise StagingError("Could not verify the private PDF schema.")
    return rows[0]


def apply(token):
    paths = []
    for name, expected in PROPOSALS.items():
        raw = (SQL_DIR / "proposals" / f"{name}.sql").read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise StagingError(f"The reviewed digest for {name} did not match.")
        paths.append(raw.decode("utf-8"))
    before = state(token)
    if (before["database_bytes"] >= 200_000_000 or before["pending_jobs"] != 0
            or not before["forced_rls"] or not before["rpc_isolation"]):
        raise StagingError("The database headroom, queue or RPC permission checks failed.")
    for done, sql in zip((before["expanded_bytes"], before["expanded_evidence"]), paths, strict=True):
        if not done:
            query(token, sql.replace("begin;", "begin;\nset local lock_timeout = '3s';", 1), read_only=False)
    after = state(token)
    if not all(after[key] for key in ("forced_rls", "rpc_isolation", "expanded_bytes", "expanded_evidence")):
        raise StagingError("The capacity postflight did not confirm the bounds and permissions.")
    return after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    options = parser.parse_args()
    try:
        token = token_from_file()
        print(json.dumps(apply(token) if options.apply else state(token), indent=2))
    except (StagingError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
