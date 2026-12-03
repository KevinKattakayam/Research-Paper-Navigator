import pytest

from evaluation.private_pdf_cutover import ABSENT, READY, cutover
from evaluation.supabase_migrations import PRESENT, VERSIONS, StagingError

PREREQUISITES = [
    {"version": version, "status": PRESENT, "bucket_ready": True} for version in VERSIONS
]


def test_cutover_applies_only_pinned_pending_proposal_then_reverifies():
    replies = iter([PREREQUISITES, [ABSENT], [], [READY]])
    actions = []

    def send(sql, *, read_only):
        actions.append(read_only)
        if not read_only:
            assert "create policy rpn_staging_backend_only" in sql
        return next(replies)

    cutover(send, apply=True)
    assert actions == [True, True, False, True]


@pytest.mark.parametrize("state", [READY, ABSENT | {"legacy_bucket_objects": 1}, ABSENT | {"rpcs_present": 1}])
def test_cutover_never_writes_again_or_writes_to_nonempty_or_partial_state(state):
    replies = iter([PREREQUISITES, [state]])

    def send(sql, *, read_only):
        assert read_only
        return next(replies)

    if state == READY:
        cutover(send, apply=True)
    else:
        with pytest.raises(StagingError):
            cutover(send, apply=True)
