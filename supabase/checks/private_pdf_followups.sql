with expected(signature) as (values
    ('public.rpn_private_pdf_list(uuid,uuid,uuid)'),
    ('public.rpn_cloud_web_session_active(uuid,uuid)'),
    ('public.rpn_publish_private_pdf_evidence(uuid,uuid,uuid,uuid,jsonb)')
), checked as (
    select p.oid, p.prosecdef, p.proconfig, expected.signature
    from expected left join pg_proc p on p.oid = to_regprocedure(expected.signature)
), states as (
    select
      coalesce(position('350000000' in pg_get_functiondef(to_regprocedure('public.rpn_private_pdf_put(uuid,uuid,uuid,text)'))) > 0
        and position('Account PDF quota reached.' in pg_get_functiondef(to_regprocedure('public.rpn_private_pdf_put(uuid,uuid,uuid,text)'))) > 0,false) as quota_present,
      (select count(oid) from checked where signature <> 'public.rpn_publish_private_pdf_evidence(uuid,uuid,uuid,uuid,jsonb)') as catalogue_functions,
      (select count(oid) from checked where signature = 'public.rpn_publish_private_pdf_evidence(uuid,uuid,uuid,uuid,jsonb)') as evidence_functions,
      (select count(*) from pg_attribute where attrelid = 'rpn_cloud.papers'::regclass and attname = 'private_document_id' and not attisdropped) as evidence_column,
      (select count(*) from pg_trigger where tgrelid = 'rpn_cloud.private_pdfs'::regclass and tgname = 'private_pdf_evidence_erase' and tgenabled = 'O') as evidence_trigger,
      (select coalesce(bool_and(not prosecdef and 'search_path=""' = any(proconfig)
        and has_function_privilege('service_role', oid, 'EXECUTE')
        and not has_function_privilege('authenticated', oid, 'EXECUTE')
        and not has_function_privilege('anon', oid, 'EXECUTE')), true) from checked where oid is not null) as rpc_safe
)
select *, has_database_privilege('service_role', current_database(), 'CONNECT') as quota_size_read_allowed
from states;
