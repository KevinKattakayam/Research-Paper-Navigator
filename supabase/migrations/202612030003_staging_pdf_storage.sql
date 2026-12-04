-- Private, explicitly enrolled staging workspaces. Configure the bucket via Storage before applying.
begin;

do $$
begin
    if not exists (
        select 1 from storage.buckets
        where id = 'rpn-staging-pdfs' and public is false
            and file_size_limit = 2097152 and allowed_mime_types = array['application/pdf']
    ) then
        raise exception 'Create private bucket rpn-staging-pdfs with a 2097152 byte limit and application/pdf only.';
    end if;
end
$$;

create table rpn_cloud.pdf_staging_enrollments (
    workspace_id uuid primary key references rpn_cloud.workspaces(id) on delete restrict,
    enrollment_slot smallint not null unique check (enrollment_slot between 1 and 2),
    uploads_enabled boolean not null default false
);

alter table rpn_cloud.pdf_staging_enrollments enable row level security;
alter table rpn_cloud.pdf_staging_enrollments force row level security;
revoke all on rpn_cloud.pdf_staging_enrollments from public, anon, authenticated, service_role;
grant select on rpn_cloud.pdf_staging_enrollments to authenticated;
create policy owner_read on rpn_cloud.pdf_staging_enrollments for select to authenticated
    using (exists (select 1 from rpn_cloud.workspaces w where w.id = workspace_id));

create function rpn_cloud.staging_pdf_allowed(object_name text, object_owner text, for_upload boolean)
returns boolean
language sql stable security invoker set search_path = ''
as $$
    select object_owner = (select auth.uid())::text and exists (
        select 1
        from rpn_cloud.pdf_staging_enrollments e join rpn_cloud.workspaces w on w.id = e.workspace_id
        where w.id::text = pg_catalog.split_part(object_name, '/', 1)
            and object_name = w.id::text || '/' || pg_catalog.split_part(object_name, '/', 2)
            and pg_catalog.split_part(object_name, '/', 2) ~ '^slot-[1-4]\.pdf$'
            and (not for_upload or e.uploads_enabled)
    );
$$;
revoke execute on function rpn_cloud.staging_pdf_allowed(text, text, boolean)
    from public, anon, authenticated, service_role;
grant execute on function rpn_cloud.staging_pdf_allowed(text, text, boolean) to authenticated;

-- Restrictive rules also protect this bucket if a separate permissive Storage policy exists.
create policy rpn_staging_no_anon on storage.objects as restrictive for all to anon
    using (bucket_id <> 'rpn-staging-pdfs') with check (bucket_id <> 'rpn-staging-pdfs');
create policy rpn_staging_read_scope on storage.objects as restrictive for select to authenticated
    using (bucket_id <> 'rpn-staging-pdfs' or rpn_cloud.staging_pdf_allowed(name, owner_id, false));
create policy rpn_staging_insert_scope on storage.objects as restrictive for insert to authenticated
    with check (bucket_id <> 'rpn-staging-pdfs' or rpn_cloud.staging_pdf_allowed(name, owner_id, true));
create policy rpn_staging_delete_scope on storage.objects as restrictive for delete to authenticated
    using (bucket_id <> 'rpn-staging-pdfs' or rpn_cloud.staging_pdf_allowed(name, owner_id, false));
create policy rpn_staging_no_update on storage.objects as restrictive for update to authenticated
    using (bucket_id <> 'rpn-staging-pdfs') with check (bucket_id <> 'rpn-staging-pdfs');

create policy rpn_staging_read on storage.objects for select to authenticated
    using (bucket_id = 'rpn-staging-pdfs');
create policy rpn_staging_insert on storage.objects for insert to authenticated
    with check (bucket_id = 'rpn-staging-pdfs');
create policy rpn_staging_delete on storage.objects for delete to authenticated
    using (bucket_id = 'rpn-staging-pdfs');

commit;
