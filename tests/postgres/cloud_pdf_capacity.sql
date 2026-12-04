\set ON_ERROR_STOP on
begin;
set local role service_role;
do $$
declare
    actor uuid := '66666666-6666-4666-8666-666666666666';
    session uuid := '77777777-7777-4777-8777-777777777777';
    workspace uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    document uuid;
    manifest jsonb;
    source bytea := convert_to('%PDF-' || repeat('x', 10485755), 'UTF8');
    payload text;
begin
    payload := replace(encode(source, 'base64'), chr(10), '');
    document := public.rpn_enqueue_private_pdf(actor, session, workspace, payload);
    if document is null
        or public.rpn_enqueue_private_pdf(actor, session, workspace, payload) is distinct from document then
        raise exception '10 MiB capacity or duplicate detection failed';
    end if;
    if decode(public.rpn_private_pdf_read(actor, session, workspace, document), 'base64') is distinct from source then
        raise exception 'Full-size payload changed';
    end if;
    manifest := jsonb_build_object(
        'sha256', encode(sha256(source), 'hex'),
        'pages', (select jsonb_agg(jsonb_build_object('page', n, 'size', jsonb_build_array(600, 800)) order by n)
                  from generate_series(1, 13) n),
        'passages', (select jsonb_agg(jsonb_build_object('ordinal', n, 'page', 13,
                     'quote', 'Verified test line ' || n, 'bbox', jsonb_build_array(1, 1, 50, 30), 'kind', 'text') order by n)
                     from generate_series(1, 513) n));
    if public.rpn_publish_private_pdf_evidence(actor, session, workspace, document, manifest)
        is distinct from encode(sha256(source), 'hex') then
        raise exception 'Publication rejected qualified evidence';
    end if;
    for n in 1..3 loop
        perform public.rpn_enqueue_private_pdf(actor, session, workspace,
            replace(encode(set_byte(source, 5, n), 'base64'), chr(10), ''));
    end loop;
    begin
        perform public.rpn_enqueue_private_pdf(actor, session, workspace,
            replace(encode(set_byte(source, 5, 9), 'base64'), chr(10), ''));
        raise exception 'Account byte quota not enforced';
    exception when raise_exception then
        if sqlerrm <> 'Account PDF quota reached.' then raise; end if;
    end;
    begin
        perform public.rpn_enqueue_private_pdf(actor, session, workspace,
            replace(encode(source || decode('00', 'hex'), 'base64'), chr(10), ''));
        raise exception 'Document capacity not enforced';
    exception when invalid_parameter_value then
        null;
    end;
    if not public.rpn_private_pdf_delete(actor, session, workspace, document) then
        raise exception 'Could not delete source';
    end if;
    if public.rpn_private_pdf_read(actor, session, workspace, document) is not null then
        raise exception 'Deleted source remained accessible';
    end if;
    if public.rpn_enqueue_private_pdf(actor, session, workspace,
        replace(encode(set_byte(source, 5, 9), 'base64'), chr(10), '')) is null then
        raise exception 'Deletion did not release capacity';
    end if;
end $$;
rollback;
