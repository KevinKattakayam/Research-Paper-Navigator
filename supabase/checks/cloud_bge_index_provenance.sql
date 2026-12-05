select
    pg_catalog.pg_database_size(current_database())::bigint as database_bytes,
    pg_catalog.pg_total_relation_size('rpn_cloud.bge_vectors'::regclass)::bigint as vector_storage_bytes,
    (select relrowsecurity from pg_catalog.pg_class where oid = 'rpn_cloud.bge_vectors'::regclass) as rls_enabled,
    (select relforcerowsecurity from pg_catalog.pg_class where oid = 'rpn_cloud.bge_vectors'::regclass) as forced_rls,
    exists (
        select 1 from pg_catalog.pg_proc
        where oid = pg_catalog.to_regprocedure('public.rpn_bge_document_sources(uuid,uuid,uuid,uuid)')
          and prosrc like '%indexed_ids%'
    ) as exact_index_ids_present,
    exists (
        select 1 from pg_catalog.pg_proc
        where oid = pg_catalog.to_regprocedure('public.rpn_bge_document_sources(uuid,uuid,uuid,uuid)')
    ) as base_function_present,
    pg_catalog.has_function_privilege(
        'service_role', 'public.rpn_bge_document_sources(uuid,uuid,uuid,uuid)', 'EXECUTE'
    ) as service_role_execute,
    not pg_catalog.has_function_privilege(
        'authenticated', 'public.rpn_bge_document_sources(uuid,uuid,uuid,uuid)', 'EXECUTE'
    ) as authenticated_denied,
    not pg_catalog.has_function_privilege(
        'anon', 'public.rpn_bge_document_sources(uuid,uuid,uuid,uuid)', 'EXECUTE'
    ) as anon_denied,
    exists (select 1 from pg_catalog.pg_class
            where oid = 'rpn_cloud.bge_vectors'::regclass) as vector_table_present;
