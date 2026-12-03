#!/usr/bin/env bash
set -euo pipefail
container="rpn-private-pdf-$BASHPID"
repository=$(cd "$(dirname "$0")/../.." && pwd)
docker run -d --pull=never --network none --name "$container" \
    -e POSTGRES_HOST_AUTH_METHOD=trust \
    --mount "type=bind,src=$repository/tests/postgres,dst=/rpn-tests,readonly" \
    --mount "type=bind,src=$repository/supabase,dst=/rpn-sql,readonly" postgres:16 >/dev/null
trap 'docker rm -fv "$container" >/dev/null' EXIT
for _ in $(seq 1 20); do
    if docker exec "$container" pg_isready -q -h 127.0.0.1 -U postgres; then break; fi
    sleep 1
done
pg=(docker exec "$container" psql -X -q -U postgres -d postgres -v ON_ERROR_STOP=1)
"${pg[@]}" -f /rpn-tests/supabase_auth_fixture.sql \
    -c 'create table auth.sessions (id uuid primary key, user_id uuid not null references auth.users on delete cascade)' \
    -c 'grant usage on schema auth to service_role' \
    -f /rpn-tests/supabase_storage_fixture.sql \
    -f /rpn-sql/migrations/202612030001_cloud_workspaces.sql \
    -f /rpn-sql/migrations/202612030002_cloud_evidence.sql \
    -f /rpn-sql/migrations/202612030003_staging_pdf_storage.sql \
    -f /rpn-sql/proposals/202612030004_private_pdf_delivery.sql \
    -f /rpn-sql/proposals/202612030006_private_pdf_catalogue.sql \
    -f /rpn-tests/private_pdf_delivery.sql \
    -f /rpn-sql/proposals/202612030005_private_pdf_account_quota.sql \
    -f /rpn-tests/private_pdf_quota.sql \
    -f /rpn-sql/proposals/202612030007_private_pdf_evidence.sql \
    -f /rpn-tests/private_pdf_evidence.sql >/dev/null
test "$("${pg[@]}" -Atf /rpn-sql/checks/private_pdf_cutover.sql)" = '1|4|t|1|t|t|0'
printf 'Private PDF database acceptance passed.\n'
