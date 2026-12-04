\set ON_ERROR_STOP on
insert into auth.users(id) values ('66666666-6666-4666-8666-666666666666');
insert into auth.sessions(id,user_id) values ('77777777-7777-4777-8777-777777777777','66666666-6666-4666-8666-666666666666');
insert into rpn_cloud.workspaces (id, owner_id, slot, title)
values ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','66666666-6666-4666-8666-666666666666',1,'Durable queue');
set role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    document uuid;
    previous_claim jsonb;
    new_claim jsonb;
begin
    document := public.rpn_enqueue_private_pdf(actor, session, workspace, 'JVBERi1maXh0dXJl');
    if document is null or public.rpn_enqueue_private_pdf(actor, session, workspace, 'JVBERi1maXh0dXJl')
        is distinct from document then raise exception 'duplicate upload allocated a new document'; end if;
    previous_claim := public.rpn_claim_private_pdf_ingestion();
    if (previous_claim->>'document')::uuid is distinct from document
        or public.rpn_claim_private_pdf_ingestion() is not null then raise exception 'active lease was duplicated'; end if;
    update rpn_cloud.private_pdf_jobs set lease_until = now() - interval '1 second' where document_id = document;
    new_claim := public.rpn_claim_private_pdf_ingestion();
    if new_claim->>'lease' is null or new_claim->>'lease' = previous_claim->>'lease'
        or public.rpn_finish_private_pdf_ingestion(document, (previous_claim->>'lease')::uuid, null)
        then raise exception 'stale lease could finish'; end if;
    if not public.rpn_finish_private_pdf_ingestion(document, (new_claim->>'lease')::uuid, null)
        then raise exception 'recoverable failure could not be requeued'; end if;
    new_claim := public.rpn_claim_private_pdf_ingestion();
    if not public.rpn_finish_private_pdf_ingestion(document, (new_claim->>'lease')::uuid, null)
        then raise exception 'retry cap did not close job'; end if;
    if (select state from rpn_cloud.private_pdf_jobs where document_id = document) is distinct from 'failed'
        or public.rpn_claim_private_pdf_ingestion() is not null then raise exception 'exhausted job is still eligible'; end if;
    if not public.rpn_private_pdf_delete(actor, session, workspace, document)
        then raise exception 'document did not delete'; end if;
    if exists (select 1 from rpn_cloud.private_pdf_jobs where document_id = document)
        then raise exception 'deleted PDF retained an orphan job'; end if;
    perform public.rpn_enqueue_private_pdf(actor, session, workspace, 'JVBERi1maXh0dXJl');
end $$;
reset role;
