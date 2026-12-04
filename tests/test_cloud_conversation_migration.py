import pytest

from evaluation import cloud_conversation_migration as runner
from evaluation.supabase_migrations import StagingError


def vector_row(**changes):
    row = {
        "database_bytes": 13_000_000,
        "vector_storage_bytes": 16_384,
        "existing_vectors": 0,
        "forced_rls": True,
        "consent_columns": 2,
        "consent_constraint": True,
        "installed_functions": 2,
        "prerequisites_present": True,
        "restricted_access": True,
    }
    return row | changes


def conversation_row(installed=False, **changes):
    row = {
        "database_bytes": 13_010_000,
        "conversation_storage_bytes": 16_384 if installed else 0,
        "estimated_stored_turns": 0,
        "vector_migration_020_present": True,
        "prerequisites_present": True,
    }
    row.update({field: installed for field in runner.SHAPE_FIELDS})
    return row | changes


def test_status_requires_migration_020_and_accepts_complete_pending_021():
    def send(sql, *, read_only):
        assert read_only
        if "fixture_vectors" in sql:
            return [vector_row()]
        return [conversation_row()]

    result = runner.status(send)
    assert result["migration"] == "pending"
    assert result["vector_migration_020"] == "installed"


def test_apply_021_repeats_both_postflights():
    installed = False
    calls = []

    def send(sql, *, read_only):
        nonlocal installed
        calls.append((sql, read_only))
        if "fixture_vectors" in sql:
            return [vector_row()]
        if read_only:
            return [conversation_row(installed)]
        assert "lock_timeout = '3s'" in sql and "statement_timeout = '15s'" in sql
        assert "create table rpn_cloud.research_turns" in sql
        installed = True
        return None

    result = runner.migrate(send, apply=True)
    assert result["migration"] == "installed"
    assert [read_only for _, read_only in calls] == [True, True, False, True, True]


def test_apply_is_idempotent_when_021_is_already_installed():
    def send(sql, *, read_only):
        assert read_only
        return [vector_row()] if "fixture_vectors" in sql else [conversation_row(installed=True)]

    result = runner.migrate(send, apply=True)
    assert result["migration"] == "installed"


def test_status_rejects_partial_or_unsafe_021_without_writes():
    bad_rows = [
        conversation_row() | {"forced_rls": True},
        conversation_row() | {"function_grants_restricted": True},
        conversation_row() | {"database_bytes": runner.MAX_DATABASE_BYTES + 1},
        conversation_row() | {"vector_migration_020_present": False},
    ]
    for bad in bad_rows:
        def send(sql, *, read_only):
            assert read_only
            if "fixture_vectors" in sql:
                return [vector_row()]
            return [bad]

        with pytest.raises(StagingError):
            runner.migrate(send, apply=True)


def test_status_refuses_to_apply_before_vector_020():
    def send(sql, *, read_only):
        assert read_only
        if "fixture_vectors" in sql:
            return [vector_row(consent_columns=0, installed_functions=0, consent_constraint=False)]
        raise AssertionError("Conversation preflight must not run before 020 passes.")

    with pytest.raises(StagingError, match="Migration 020"):
        runner.migrate(send, apply=True)
