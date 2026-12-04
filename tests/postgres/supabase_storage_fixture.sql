-- Shape of the two Storage metadata relations used by the staging policy.
-- This models PostgreSQL permissions, not Storage's object I/O or MIME validation.
create schema storage;
create table storage.buckets (
    id text primary key,
    public boolean not null,
    file_size_limit bigint,
    allowed_mime_types text[]
);
create table storage.objects (
    bucket_id text not null references storage.buckets(id),
    name text not null,
    owner_id text,
    primary key (bucket_id, name)
);
alter table storage.objects enable row level security;
grant usage on schema storage to anon, authenticated;
grant select, insert, update, delete on storage.objects to anon, authenticated;
insert into storage.buckets values ('rpn-staging-pdfs', false, 2097152, array['application/pdf']);
