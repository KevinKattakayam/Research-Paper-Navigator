with expected(signature, migration) as (values
    ('public.rpn_enqueue_private_pdf(uuid,uuid,uuid,text)', 'ingestion'),
    ('public.rpn_claim_private_pdf_ingestion()', 'ingestion'),
    ('public.rpn_finish_private_pdf_ingestion(uuid,uuid,jsonb)', 'ingestion'),
    ('public.rpn_private_pdf_ingestion_status(uuid,uuid,uuid)', 'ingestion'),
    ('public.rpn_search_workspace_evidence(uuid,text,integer)', 'lexical')
), checked as (
    select p.oid, p.prosecdef, p.proconfig, e.migration
    from expected e left join pg_proc p on p.oid = to_regprocedure(e.signature)
)
select
    (select count(oid) from checked where migration = 'ingestion') as ingestion_rpcs,
    (select count(*) from pg_class where oid = to_regclass('rpn_cloud.private_pdf_jobs')) as queue_tables,
    (select count(*) from pg_trigger where tgrelid = 'rpn_cloud.private_pdfs'::regclass
        and tgname = 'private_pdf_job_erase' and tgenabled = 'O') as cleanup_triggers,
    coalesce((select relrowsecurity and relforcerowsecurity
        and not has_table_privilege('anon',oid,'SELECT,INSERT,UPDATE,DELETE')
        and not has_table_privilege('authenticated',oid,'SELECT,INSERT,UPDATE,DELETE')
        from pg_class where oid = to_regclass('rpn_cloud.private_pdf_jobs')),false) as queue_protected,
    (select count(oid) from checked where migration = 'lexical') as lexical_rpcs,
    (select count(*) from pg_index where indexrelid = to_regclass('rpn_cloud.private_passages_english_fts')
        and indrelid = 'rpn_cloud.passages'::regclass and indisvalid and indisready) as lexical_indexes,
    coalesce((select bool_and(not prosecdef and coalesce('search_path=""' = any(proconfig),false)
        and not has_function_privilege('anon', oid, 'EXECUTE')
        and case when migration = 'ingestion' then has_function_privilege('service_role', oid, 'EXECUTE')
            and not has_function_privilege('authenticated', oid, 'EXECUTE')
        else has_function_privilege('authenticated', oid, 'EXECUTE') end)
        from checked where oid is not null),true) as rpc_safe;
