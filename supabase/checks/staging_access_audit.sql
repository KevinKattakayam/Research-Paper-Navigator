with rpc as (
    select oid from pg_proc
    where pronamespace = 'public'::regnamespace and proname in (
        'rpn_list_workspaces', 'rpn_create_workspace', 'rpn_update_workspace',
        'rpn_delete_workspace', 'rpn_list_papers', 'rpn_read_citation'
    )
), relations as (
    select oid, relrowsecurity, relforcerowsecurity from pg_class
    where relnamespace = 'rpn_cloud'::regnamespace and relkind = 'r'
)
select
    (select count(*) = 6 and bool_and(
        has_function_privilege('authenticated', oid, 'EXECUTE')
        and not has_function_privilege('anon', oid, 'EXECUTE')
    ) from rpc) as rpc_grants_ok,
    (select count(*) = 4 and bool_and(relrowsecurity and relforcerowsecurity) from relations) as forced_rls_ok,
    (select count(*) = 5 from pg_policies
     where schemaname = 'storage' and tablename = 'objects' and permissive = 'RESTRICTIVE'
       and policyname in ('rpn_staging_no_anon', 'rpn_staging_read_scope',
         'rpn_staging_insert_scope', 'rpn_staging_delete_scope', 'rpn_staging_no_update')) as storage_restrictions_ok,
    not has_schema_privilege('anon', 'rpn_cloud', 'USAGE') as anonymous_schema_denied,
    not has_table_privilege('authenticated', 'rpn_cloud.passages', 'INSERT,UPDATE,DELETE') as evidence_write_denied,
    (select count(*) >= 2 from auth.users
     where email_confirmed_at is not null and not is_anonymous) as at_least_two_confirmed_accounts;
