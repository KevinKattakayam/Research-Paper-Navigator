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
    -f /rpn-sql/proposals/202612030005_private_pdf_account_quota.sql \
    -f /rpn-tests/private_pdf_quota.sql \
    -f /rpn-sql/proposals/202612030006_private_pdf_catalogue.sql \
    -f /rpn-tests/private_pdf_delivery.sql \
    -f /rpn-sql/proposals/202612030007_private_pdf_evidence.sql \
    -f /rpn-sql/proposals/202612030008_private_pdf_ingestion.sql \
    -f /rpn-sql/proposals/202612030009_cloud_lexical_evidence.sql \
    -f /rpn-tests/private_pdf_evidence.sql \
    -f /rpn-tests/private_pdf_ingestion.sql \
    -f /rpn-sql/proposals/202612030010_cloud_ai_budget.sql \
    -f /rpn-tests/cloud_ai_budget.sql \
    -f /rpn-sql/proposals/202612030011_public_fixture_vectors.sql \
    -f /rpn-tests/public_fixture_vectors.sql \
    -f /rpn-sql/proposals/202612030012_cloud_saved_evidence_reports.sql \
    -f /rpn-tests/cloud_saved_evidence_reports.sql \
    -f /rpn-sql/proposals/202612030013_cloud_oauth_workspace.sql \
    -f /rpn-tests/cloud_oauth_workspace.sql \
    -c 'create role supabase_auth_admin nologin' \
    -f /rpn-sql/proposals/202612030014_cloud_public_signup_gate.sql \
    -f /rpn-tests/cloud_public_signup_gate.sql \
    -f /rpn-sql/proposals/202612030015_cloud_workspace_session.sql \
    -f /rpn-tests/cloud_workspace_session.sql >/dev/null
test "$("${pg[@]}" -Atf /rpn-sql/checks/private_pdf_cutover.sql)" = '1|4|t|1|t|t|0'
test "$("${pg[@]}" -Atf /rpn-sql/checks/private_pdf_followups.sql)" = 't|2|1|1|1|t|t'
test "$("${pg[@]}" -Atf /rpn-sql/checks/private_pdf_pipeline.sql)" = '4|1|1|t|1|1|t'
docker restart "$container" >/dev/null
for _ in $(seq 1 20); do
    if docker exec "$container" pg_isready -q -h 127.0.0.1 -U postgres; then break; fi
    sleep 1
done
test "$("${pg[@]}" -Atc "select count(*) from rpn_cloud.private_pdf_jobs where state = 'queued'")" = 1
claims=$(mktemp -d)
trap 'docker rm -fv "$container" >/dev/null; rm -r "$claims"' EXIT
claim="set role service_role; select public.rpn_claim_private_pdf_ingestion() is not null"
"${pg[@]}" -Atc "$claim" > "$claims/first" &
first=$!
"${pg[@]}" -Atc "$claim" > "$claims/second" &
second=$!
wait "$first"
wait "$second"
test "$(sort "$claims/first" "$claims/second" | paste -sd ' ')" = 'f t'
"${pg[@]}" -f /rpn-sql/proposals/202612030016_cloud_pdf_capacity.sql \
    -f /rpn-sql/proposals/202612030017_cloud_pdf_evidence_capacity.sql \
    -f /rpn-sql/proposals/202612030018_cloud_ai_hybrid_budget.sql \
    -f /rpn-tests/cloud_ai_hybrid_budget.sql \
    -f /rpn-tests/cloud_pdf_capacity.sql \
    -f /rpn-sql/proposals/202612030019_cloud_research_sources.sql \
    -f /rpn-tests/cloud_research_sources.sql >/dev/null
pending=$("${pg[@]}" -Atf /rpn-sql/checks/cloud_workspace_vectors.sql)
[[ "$pending" == *'|t|0|f|0|t|t' ]]
"${pg[@]}" -f /rpn-sql/proposals/202612030020_consent_scoped_workspace_vectors.sql \
    -f /rpn-sql/proposals/202612030021_cloud_research_conversations.sql \
    -f /rpn-tests/cloud_workspace_vectors.sql >/dev/null
installed=$("${pg[@]}" -Atf /rpn-sql/checks/cloud_workspace_vectors.sql)
[[ "$installed" == *'|t|2|t|2|t|t' ]]
"${pg[@]}" -f /rpn-sql/proposals/202612030022_cloud_groq_budget.sql \
    -f /rpn-tests/cloud_groq_budget.sql \
    -f /rpn-sql/proposals/202612030023_cloud_groq_minute_and_novelty.sql \
    -f /rpn-tests/cloud_groq_minute.sql >/dev/null
"${pg[@]}" -f /rpn-sql/proposals/202612030024_cloud_document_embeddings.sql \
    -f /rpn-sql/proposals/202612030025_cloud_numerical_records.sql \
    -f /rpn-sql/proposals/202612030026_cloud_claim_graph.sql \
    -f /rpn-sql/proposals/202612030027_cloud_bge_index_provenance.sql \
    -f /rpn-sql/proposals/202612030028_cloud_scientific_records.sql \
    -f /rpn-sql/proposals/202612030029_cloud_gap_challenges.sql \
    -f /rpn-sql/proposals/202612030030_cloud_claim_comparisons.sql \
    -f /rpn-sql/proposals/202612030031_cloud_synthesis.sql \
    -f /rpn-sql/proposals/202612030032_cloud_stress.sql \
    -f /rpn-sql/proposals/202612030033_cloud_semantic_comparisons.sql \
    -f /rpn-sql/proposals/202612030034_cloud_experiment_plans.sql \
    -f /rpn-sql/proposals/202612030035_cloud_literature_reviews.sql \
    -f /rpn-sql/proposals/202612030036_cloud_research_workflows.sql \
    -f /rpn-sql/proposals/202612030037_cloud_scientific_reports.sql \
    -f /rpn-sql/proposals/202612030038_cloud_review_workspace_erasure.sql \
    -f /rpn-tests/cloud_document_embeddings.sql \
    -f /rpn-sql/proposals/202612070039_cloud_claim_table_provenance.sql \
    -f /rpn-tests/cloud_table_provenance.sql \
    -f /rpn-sql/proposals/202612070040_cloud_pdf_table_capacity.sql >/dev/null
provenance=$("${pg[@]}" -AtF '|' -f /rpn-sql/checks/cloud_bge_index_provenance.sql)
[[ "$provenance" =~ ^[0-9]+\|[0-9]+\|t\|t\|t\|t\|t\|t\|t\|t$ ]]
printf 'Private PDF database acceptance passed.\n'
