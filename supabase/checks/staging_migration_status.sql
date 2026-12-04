-- Read-only object inventory for the Supabase SQL Editor.
-- A complete set of objects is a schema check, not a migration ledger.
with expected(version, object_name, present) as (
    values
        ('202612030001', 'rpn_cloud', to_regnamespace('rpn_cloud') is not null),
        ('202612030001', 'workspaces', to_regclass('rpn_cloud.workspaces') is not null),
        ('202612030001', 'rpn_list_workspaces', to_regprocedure('public.rpn_list_workspaces()') is not null),
        ('202612030001', 'rpn_create_workspace', to_regprocedure('public.rpn_create_workspace(text)') is not null),
        ('202612030001', 'rpn_update_workspace', to_regprocedure('public.rpn_update_workspace(uuid,text,text)') is not null),
        ('202612030001', 'rpn_delete_workspace', to_regprocedure('public.rpn_delete_workspace(uuid)') is not null),
        ('202612030002', 'papers', to_regclass('rpn_cloud.papers') is not null),
        ('202612030002', 'passages', to_regclass('rpn_cloud.passages') is not null),
        ('202612030002', 'rpn_list_papers', to_regprocedure('public.rpn_list_papers(uuid,integer)') is not null),
        ('202612030002', 'rpn_read_citation', to_regprocedure('public.rpn_read_citation(uuid,text)') is not null),
        ('202612030003', 'pdf_staging_enrollments', to_regclass('rpn_cloud.pdf_staging_enrollments') is not null),
        ('202612030003', 'staging_pdf_allowed', to_regprocedure('rpn_cloud.staging_pdf_allowed(text,text,boolean)') is not null)
    union all
    select relation_version, relation_name || ' forced RLS', exists (
        select 1 from pg_class
        where oid = to_regclass('rpn_cloud.' || relation_name)
            and relrowsecurity and relforcerowsecurity
    )
    from (values
        ('202612030001', 'workspaces'),
        ('202612030002', 'papers'),
        ('202612030002', 'passages'),
        ('202612030003', 'pdf_staging_enrollments')
    ) as relations(relation_version, relation_name)
    union all
    select '202612030003', policy_name, exists (
        select 1 from pg_policies
        where schemaname = 'storage' and tablename = 'objects' and policyname = policy_name
    )
    from unnest(array[
        'rpn_staging_no_anon', 'rpn_staging_read_scope', 'rpn_staging_insert_scope',
        'rpn_staging_delete_scope', 'rpn_staging_no_update', 'rpn_staging_read',
        'rpn_staging_insert', 'rpn_staging_delete'
    ]) as policies(policy_name)
)
select version,
    case when bool_and(present) then 'objects_present'
         when bool_or(present) then 'partial_stop'
         else 'pending' end as status,
    string_agg(object_name, ', ' order by object_name) filter (where not present) as missing_objects,
    exists (
        select 1 from storage.buckets
        where id = 'rpn-staging-pdfs' and public is false
            and file_size_limit = 2097152 and allowed_mime_types = array['application/pdf']
    ) as bucket_ready
from expected
group by version
order by version;
