with expected_rpcs(signature, invoker) as (values
    ('public.rpn_private_pdf_put(uuid,uuid,uuid,text)', true),
    ('public.rpn_private_pdf_read(uuid,uuid,uuid,uuid)', true),
    ('public.rpn_private_pdf_delete(uuid,uuid,uuid,uuid)', true),
    ('rpn_cloud.private_pdf_active_session(uuid,uuid)', false)
), privileges as (
    select count(p.oid) as found,
        bool_and(p.oid is not null and p.prosecdef <> r.invoker
            and (r.invoker or pg_get_userbyid(p.proowner) = 'postgres')
            and 'search_path=""' = any(p.proconfig)
            and has_function_privilege('service_role', p.oid, 'EXECUTE')
            and not has_function_privilege('authenticated', p.oid, 'EXECUTE')
            and not has_function_privilege('anon', p.oid, 'EXECUTE')) as backend_only
    from expected_rpcs r left join pg_proc p on p.oid = to_regprocedure(r.signature)
), storage_gate as (
    select count(*) as found, bool_and(permissive = 'RESTRICTIVE' and cmd = 'ALL'
        and roles @> array['anon','authenticated']::name[]
        and qual = '(bucket_id <> ''rpn-staging-pdfs''::text)'
        and with_check = '(bucket_id <> ''rpn-staging-pdfs''::text)') as browser_blocked
    from pg_policies where schemaname='storage' and tablename='objects'
        and policyname='rpn_staging_backend_only'
), relation as (
    select oid, relrowsecurity, relforcerowsecurity
    from pg_class where oid = to_regclass('rpn_cloud.private_pdfs')
)
select
    (select count(*) from relation) as tables_present,
    privileges.found as rpcs_present,
    coalesce(privileges.backend_only, false) as rpc_grants_verified,
    storage_gate.found as storage_policies_present,
    coalesce(storage_gate.browser_blocked, false) as browser_storage_blocked,
    coalesce((select relrowsecurity and relforcerowsecurity
        and not has_table_privilege('anon', oid, 'SELECT,INSERT,UPDATE,DELETE')
        and not has_table_privilege('authenticated', oid, 'SELECT,INSERT,UPDATE,DELETE')
        from relation), false) as private_table_verified,
    (select count(*) from storage.objects where bucket_id='rpn-staging-pdfs') as legacy_bucket_objects
from privileges cross join storage_gate;
