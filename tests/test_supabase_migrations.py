import io
import json
from urllib.error import HTTPError

import pytest

from evaluation import supabase_migrations as runner


def rows(*statuses, ready=True):
    return [
        {"version": version, "status": status, "bucket_ready": ready}
        for version, status in zip(runner.VERSIONS, statuses, strict=True)
    ]


def test_migration_runner_skips_applied_and_verifies_each_pending_write():
    present, pending = runner.PRESENT, runner.PENDING
    replies = iter([
        rows(present, pending, pending), None,
        rows(present, present, pending), None, rows(present, present, present),
    ])
    seen = []

    def send(sql, *, read_only):
        seen.append((sql, read_only))
        return next(replies)

    runner.migrate(send, apply=True)
    assert [read_only for _, read_only in seen] == [True, False, True, False, True]
    assert "create table rpn_cloud.papers" in seen[1][0]
    assert "create table rpn_cloud.pdf_staging_enrollments" in seen[3][0]


@pytest.mark.parametrize("response", [
    rows(runner.PENDING, runner.PRESENT, runner.PENDING),
    rows(runner.PRESENT, "partial_stop", runner.PENDING),
    rows(runner.PENDING, runner.PENDING, runner.PENDING, ready=False),
])
def test_migration_runner_stops_before_any_write(response):
    def send(sql, *, read_only):
        assert read_only
        return response

    with pytest.raises(runner.StagingError):
        runner.migrate(send, apply=True)


def test_management_request_is_fixed_and_errors_omit_response_body():
    token = "sbp_synthetic_fixture_only"

    def transport(request, *, timeout):
        assert timeout == 20
        assert request.full_url == runner.QUERY_URL
        assert request.get_header("Authorization") == f"Bearer {token}"
        assert json.loads(request.data) == {"query": "select 1", "read_only": True}
        raise HTTPError(request.full_url, 403, "fixture", {}, io.BytesIO(token.encode()))

    with pytest.raises(runner.StagingError, match="HTTP 403") as failure:
        runner.query(token, "select 1", read_only=True, open_response=transport)
    assert token not in str(failure.value)
