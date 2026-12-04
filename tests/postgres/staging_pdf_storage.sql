\set ON_ERROR_STOP on
insert into rpn_cloud.pdf_staging_enrollments (workspace_id, enrollment_slot, uploads_enabled)
select id, 1, true from rpn_cloud.workspaces where title = 'Reused slot';

-- A broad policy must not grant access to the dedicated private bucket.
create policy fixture_permissive on storage.objects for all to anon, authenticated using (true) with check (true);
select set_config('rpn_test.pdf_workspace', id::text, false) from rpn_cloud.workspaces where title = 'Reused slot';

set role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', false);
do $$
declare
    root text := current_setting('rpn_test.pdf_workspace');
    subject text := auth.uid()::text;
begin
    insert into storage.objects values ('rpn-staging-pdfs', root || '/slot-1.pdf', subject);
    begin
        insert into storage.objects values ('rpn-staging-pdfs', root || '/slot-5.pdf', subject);
        raise exception 'extra PDF slot was accepted';
    exception when insufficient_privilege then null;
    end;
    begin
        insert into storage.objects values ('rpn-staging-pdfs', root || '/folder/slot-2.pdf', subject);
        raise exception 'nested PDF filename was accepted';
    exception when insufficient_privilege then null;
    end;
    begin
        insert into storage.objects values ('rpn-staging-pdfs', root || '/slot-2.pdf', 'someone-else');
        raise exception 'object owner spoofing succeeded';
    exception when insufficient_privilege then null;
    end;
    update storage.objects set name = root || '/slot-2.pdf' where bucket_id = 'rpn-staging-pdfs';
    if found then raise exception 'staged object was overwritten'; end if;
    if (select count(*) from storage.objects where bucket_id = 'rpn-staging-pdfs') <> 1 then
        raise exception 'owner cannot read own staged object';
    end if;
end
$$;
reset role;

set role anon;
do $$
begin
    if exists (select from storage.objects) then raise exception 'anonymous read succeeded'; end if;
end
$$;
reset role;

set role authenticated;
select set_config('request.jwt.claim.sub', '22222222-2222-4222-8222-222222222222', false);
do $$
begin
    if exists (select from storage.objects) then raise exception 'cross-workspace read succeeded'; end if;
    delete from storage.objects where bucket_id = 'rpn-staging-pdfs';
    if found then raise exception 'cross-workspace delete succeeded'; end if;
    begin
        insert into storage.objects values ('rpn-staging-pdfs',
            current_setting('rpn_test.second_workspace') || '/slot-1.pdf', auth.uid()::text);
        raise exception 'an unenrolled workspace uploaded a PDF';
    exception when insufficient_privilege then null;
    end;
end
$$;
reset role;

update rpn_cloud.pdf_staging_enrollments set uploads_enabled = false;
set role authenticated;
select set_config('request.jwt.claim.sub', '11111111-1111-4111-8111-111111111111', false);
do $$
begin
    begin
        insert into storage.objects values ('rpn-staging-pdfs',
            current_setting('rpn_test.pdf_workspace') || '/slot-2.pdf', auth.uid()::text);
        raise exception 'a paused workspace uploaded a PDF';
    exception when insufficient_privilege then null;
    end;
    delete from storage.objects where bucket_id = 'rpn-staging-pdfs';
    if not found then raise exception 'read/delete cleanup did not survive upload pause'; end if;
end
$$;
reset role;
