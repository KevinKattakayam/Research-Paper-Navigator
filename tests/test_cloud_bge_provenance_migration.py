import pytest

from evaluation import cloud_bge_provenance_migration as runner
from evaluation.supabase_migrations import StagingError


def row(**changes):
    return {
        "database_bytes": 13_000_000,
        "vector_storage_bytes": 16_384,
        "rls_enabled": True,
        "forced_rls": True,
        "exact_index_ids_present": False,
        "base_function_present": True,
        "service_role_execute": True,
        "authenticated_denied": True,
        "anon_denied": True,
        "vector_table_present": True,
    } | changes


def test_migration_preflight_is_read_only_and_checks_private_rpc_shape():
    def send(_sql, *, read_only):
        assert read_only
        return [row()]

    assert runner.status(send)["migration"] == "pending"


def test_apply_027_checks_digest_lock_bounds_and_postflight():
    installed = False
    writes = []

    def send(sql, *, read_only):
        nonlocal installed
        if read_only:
            return [row(exact_index_ids_present=installed)]
        writes.append(sql)
        installed = True
        return None

    result = runner.migrate(send, apply=True)
    assert result["migration"] == "installed"
    assert len(writes) == 1
    assert "lock_timeout = '3s'" in writes[0]
    assert "statement_timeout = '15s'" in writes[0]
    assert "indexed_ids" in writes[0]


def test_partial_or_unsafe_preflight_fails_closed_without_writes():
    for invalid in (row(forced_rls=False), row(anon_denied=False),
                    row(database_bytes=runner.MAX_DATABASE_BYTES),
                    row(vector_storage_bytes=runner.MAX_VECTOR_STORAGE_BYTES)):
        def send(_sql, *, read_only):
            assert read_only
            return [invalid]

        with pytest.raises(StagingError):
            runner.migrate(send, apply=True)
