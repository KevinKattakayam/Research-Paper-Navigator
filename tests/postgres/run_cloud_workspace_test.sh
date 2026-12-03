#!/usr/bin/env bash
# Run against a disposable container with no network or host port.
set -euo pipefail
container="rpn-pg-test-$BASHPID"
repo=$(cd "$(dirname "$0")/../.." && pwd)
cleanup() {
    docker rm -fv "$container" >/dev/null 2>&1 || true
}
docker run -d --pull=never --network none --name "$container" \
    -e POSTGRES_HOST_AUTH_METHOD=trust \
    --mount "type=bind,src=$repo/tests/postgres,dst=/rpn-tests,readonly" \
    --mount "type=bind,src=$repo/supabase/migrations,dst=/rpn-migrations,readonly" \
    postgres:16 >/dev/null
trap cleanup EXIT
wait_ready() {
    for _ in $(seq 1 30); do
        if docker exec "$container" pg_isready -q -h 127.0.0.1 -U postgres; then return; fi
        sleep 1
    done
    docker logs --tail 20 "$container"
    return 1
}
wait_ready
pg=(docker exec "$container" psql -X -q -U postgres -d postgres -v ON_ERROR_STOP=1)
"${pg[@]}" -f /rpn-tests/supabase_auth_fixture.sql \
    -f /rpn-migrations/202612030001_cloud_workspaces.sql \
    -f /rpn-tests/cloud_workspaces.sql \
    -f /rpn-migrations/202612030002_cloud_evidence.sql \
    -f /rpn-tests/cloud_evidence.sql \
    -f /rpn-tests/supabase_storage_fixture.sql \
    -f /rpn-migrations/202612030003_staging_pdf_storage.sql \
    -f /rpn-tests/staging_pdf_storage.sql >/dev/null
docker restart "$container" >/dev/null
wait_ready
test "$("${pg[@]}" -Atc "select count(*) from rpn_cloud.workspaces where owner_id='11111111-1111-4111-8111-111111111111'")" = 3
test "$("${pg[@]}" -Atc "select count(*) from rpn_cloud.passages")" = 2
printf 'PostgreSQL workspace lifecycle, exact citation, private Storage RLS and restart passed.\n'
