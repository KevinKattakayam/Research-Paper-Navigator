with signatures(name, installed_expected) as (
    values ('public.rpn_store_workspace_vector(uuid,uuid,uuid,text,real[],boolean)', true),
           ('public.rpn_search_workspace_vectors(uuid,uuid,uuid,real[],uuid[])', true),
           ('public.rpn_reserve_cloud_ai(uuid,uuid,uuid,integer)', false),
           ('public.rpn_store_fixture_vector(uuid,uuid,uuid,text,real[])', false)
), functions as (
    select p.oid, p.prosecdef, p.proconfig, s.installed_expected
    from signatures s left join pg_proc p on p.oid = to_regprocedure(s.name)
)
select pg_database_size(current_database()) as database_bytes,
       pg_total_relation_size('rpn_cloud.fixture_vectors') as vector_storage_bytes,
       (select count(*) from rpn_cloud.fixture_vectors) as existing_vectors,
       (select relrowsecurity and relforcerowsecurity from pg_class
        where oid = 'rpn_cloud.fixture_vectors'::regclass) as forced_rls,
       (select count(*) from pg_attribute where attrelid = 'rpn_cloud.fixture_vectors'::regclass
        and attname in ('external_consent_at','external_consent_version') and not attisdropped) as consent_columns,
       exists (select 1 from pg_constraint where conrelid = 'rpn_cloud.fixture_vectors'::regclass
               and conname = 'fixture_vectors_consent_pair' and convalidated) as consent_constraint,
       count(oid) filter (where installed_expected) as installed_functions,
       count(oid) filter (where not installed_expected) = 2 as prerequisites_present,
       not has_table_privilege('anon','rpn_cloud.fixture_vectors','SELECT, INSERT, UPDATE, DELETE')
       and not has_table_privilege('authenticated','rpn_cloud.fixture_vectors','SELECT, INSERT, UPDATE, DELETE')
       and coalesce(bool_and(not prosecdef and coalesce('search_path=""' = any(proconfig),false)
           and has_function_privilege('service_role',oid,'EXECUTE')
           and not has_function_privilege('anon',oid,'EXECUTE')
           and not has_function_privilege('authenticated',oid,'EXECUTE')),false) as restricted_access
from functions where oid is not null;
