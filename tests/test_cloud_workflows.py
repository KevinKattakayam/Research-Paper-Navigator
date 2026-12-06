"""Scientific workflow definition, provenance and dependency projections."""
from uuid import UUID

import pytest

from navigator.cloud_workflows import (WorkflowCreate, Checkpoint, WorkflowDecision,
    artifact_sources, definition, visible_steps)

PAPER = 'a' * 64
OTHER = 'b' * 64
SOURCE = PAPER + '.1.1'


def test_workflow_definition_and_approval_progress():
    created = WorkflowCreate(title='Thermal baseline', objective='Trace baseline evidence.', paper_ids=[PAPER, OTHER])
    snapshot = definition(created)
    assert snapshot['external_requests'] == 0
    assert snapshot['max_attempts'] == 3
    assert snapshot['operations'][3]['depends_on'] == ['claim', 'challenge']
    assert len(visible_steps({'steps': []})) == 6
    assert visible_steps({'steps': []})[1]['ready'] is False
    steps = [{'stage': 'claim', 'state': 'approved', 'decision': 'approve', 'artifact_id': str(UUID(int=1)),
              'source_ids': [SOURCE], 'attempts': 1}]
    projected = visible_steps({'steps': steps})
    assert projected[0]['citation_ids'] == [SOURCE]
    assert projected[1]['ready'] is True
    assert projected[2]['ready'] is False
    assert Checkpoint(stage='claim', artifact_id=UUID(int=1), expected_revision=0).stage == 'claim'
    assert WorkflowDecision(stage='claim', decision='approve', note='Reviewed exact wording.',
                            expected_revision=1).decision == 'approve'


def test_checkpoint_source_links_must_be_existing_artifact_scope():
    assert artifact_sources('claim', {'paper_id': PAPER, 'citation_id': SOURCE}, [PAPER]) == [SOURCE]
    assert artifact_sources('challenge', {'candidates': [{'citation_id': SOURCE},
        {'citation_id': SOURCE}]}, [PAPER]) == [SOURCE]
    assert artifact_sources('synthesis', {'scope': [PAPER], 'source_ids': [SOURCE]}, [PAPER]) == [SOURCE]
    with pytest.raises(ValueError):
        artifact_sources('claim', {'paper_id': OTHER, 'citation_id': SOURCE}, [PAPER])
    with pytest.raises(ValueError):
        artifact_sources('synthesis', {'scope': [OTHER], 'source_ids': [SOURCE]}, [PAPER])
    with pytest.raises(ValueError):
        artifact_sources('challenge', {'candidates': []}, [PAPER])
    with pytest.raises(ValueError):
        WorkflowCreate(title='Trial', objective='Trace baseline evidence.', paper_ids=[PAPER, PAPER])


def test_workflow_routes_preserve_session_scope_and_exact_source():
    import asyncio
    import httpx2 as httpx
    from navigator.cloud_web import create_cloud_app
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation
    from tests.test_cloud_web import Auth, ORIGIN, Pdfs, WORKSPACE, Workspaces

    source = SearchCitation(id=SOURCE, paper_id=PAPER, page=1, bbox=(1, 2, 60, 20),
        section='Results', kind='text', quote='The exact thermal baseline was 23 C.',
        provenance='server_verified', document_id=UUID(int=1))
    paper = ResearchPaper(id=PAPER, title='Thermal study', authors=None, filename='thermal.pdf',
        doi=None, document_id=UUID(int=1), page_count=1, provenance='server_verified',
        created_at='2026-12-06T12:00:00Z')
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda actor, workspace: [paper] if actor == 'owner-token' and workspace == WORKSPACE else []
    workspaces.citation = lambda actor, workspace, identity: source if actor == 'owner-token' and workspace == WORKSPACE and identity == SOURCE else None
    workflow_id = str(UUID(int=101))
    claim_id = str(UUID(int=102))
    record = {'id': workflow_id, 'definition': {'title': 'Thermal review', 'objective': 'Trace baseline evidence.',
        'paper_ids': [PAPER]}, 'status': 'running', 'revision': 0, 'steps': [], 'events': []}
    events = []

    def records(actor, workspace, operation, options):
        if actor.user != 'owner-token' or workspace != WORKSPACE:
            return None
        if operation == 'list_workflows':
            return [{'id': workflow_id, 'definition': record['definition'], 'status': record['status'],
                     'completed_steps': 0}] if events else []
        if operation == 'create_workflow':
            events.append('created')
            return {'id': workflow_id}
        if operation == 'get_workflow':
            return record if events else None
        if operation == 'checkpoint_workflow':
            assert options['source_ids'] == [SOURCE]
            record['steps'] = [{'stage': 'claim', 'artifact_id': claim_id, 'source_ids': [SOURCE],
                                'state': 'awaiting_review', 'decision': None, 'attempts': 1}]
            record['revision'] += 1
            return {'revision': record['revision']}
        if operation == 'decide_workflow':
            record['steps'][0]['state'] = 'approved'
            record['steps'][0]['decision'] = 'approve'
            record['revision'] += 1
            return {'revision': record['revision']}
        return []

    pdfs.scientific_records = records
    pdfs.claim_graph = lambda actor, workspace, operation, options: (
        {'claims': [{'id': claim_id, 'paper_id': PAPER, 'citation_id': SOURCE,
                     'statement': 'The exact thermal baseline was 23 C.'}]}
        if actor.user == 'owner-token' and workspace == WORKSPACE else None)
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
        research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True)
    base = f'/api/cloud/workspaces/{WORKSPACE}/research-workflows'
    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as client:
            login = await client.post('/api/cloud/sign-in', headers={'Origin': ORIGIN},
                json={'email': 'a@example.test', 'password': 'fixture'})
            assert login.status_code == 200, login.text
            headers = {'Origin': ORIGIN, 'X-RPN-CSRF': login.json()['csrf']}
            assert (await client.post(base, headers=headers, json={'title': 'Thermal review',
                'objective': 'Trace baseline evidence.', 'paper_ids': [PAPER]})).status_code == 201
            assert (await client.get(base + '/' + workflow_id)).json()['progress'][0]['ready']
            saved = await client.post(base + '/' + workflow_id + '/checkpoints', headers=headers,
                json={'stage': 'claim', 'artifact_id': claim_id, 'expected_revision': 0})
            assert saved.status_code == 200, saved.text
            assert saved.json()['progress'][0]['citation_ids'] == [SOURCE]
            decided = await client.post(base + '/' + workflow_id + '/decisions', headers=headers,
                json={'stage': 'claim', 'decision': 'approve', 'note': 'Exact wording checked.',
                      'expected_revision': 1})
            assert decided.status_code == 200, decided.text
            assert decided.json()['progress'][1]['ready']
            assert (await client.post(base + '/' + workflow_id + '/decisions', headers=headers,
                json={'stage': 'claim', 'decision': 'approve', 'note': 'Stale.',
                      'expected_revision': 1})).status_code == 409
            login = await client.post('/api/cloud/sign-in', headers={'Origin': ORIGIN},
                json={'email': 'b@example.test', 'password': 'fixture'})
            assert login.status_code == 200
            assert (await client.get(base)).status_code == 404
            assert (await client.get(base + '/' + workflow_id)).status_code == 404
    asyncio.run(exercise())
