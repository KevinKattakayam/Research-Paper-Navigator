"""Exact-source report composition and escaped exports from authored fixtures."""
from types import SimpleNamespace
from uuid import UUID

import pytest

from navigator.cloud_reports import ScientificReportDraft, compose_report, export_report

PAPER = 'a' * 64
SOURCE = PAPER + '.1.1'
ARTIFACT = str(UUID(int=1))


def source(quote='The reported baseline was 23 C.'):
    return SimpleNamespace(id=SOURCE, paper_id=PAPER, page=1, bbox=(1, 2, 100, 20),
        section='Results', quote=quote, kind='text', provenance='server_verified')


def paper():
    return SimpleNamespace(id=PAPER, title='Controlled baseline', authors='A. Researcher',
        doi='10.1000/example', filename='baseline.pdf')


def test_report_cites_selected_artifact_and_escapes_exports():
    draft = ScientificReportDraft(title='Baseline report', objective='Inspect baseline evidence.',
        paper_ids=[PAPER], inputs=[{'kind': 'claim', 'id': ARTIFACT}],
        interpretation='A reviewer should inspect the design.')
    snapshot = compose_report(draft, [('claim', {'id': ARTIFACT, 'paper_id': PAPER,
        'citation_id': SOURCE, 'statement': 'The reported baseline was 23 C.',
        'context': {'method': 'controlled'}})], [paper()], [source()])
    assert snapshot['source_ids'] == [SOURCE]
    assert snapshot['dependencies'][0]['citation_ids'] == [SOURCE]
    for format in ('json', 'md', 'html', 'csv', 'bib', 'ris'):
        content_type, body = export_report(snapshot, format)
        assert content_type and body
    markdown = export_report(snapshot, 'md')[1]
    assert 'Controlled baseline, p. 1' in markdown
    assert '#source-1' in markdown
    html_body = export_report(snapshot | {'title': '<script>alert(1)</script>'}, 'html')[1]
    assert '<script>' not in html_body
    csv_body = export_report(snapshot | {'sections': [snapshot['sections'][0] | {'summary': '=1+1'}]}, 'csv')[1]
    assert "'=1+1" in csv_body


def test_report_rejects_foreign_or_missing_exact_evidence():
    draft = ScientificReportDraft(title='Baseline report', objective='Inspect baseline evidence.',
        paper_ids=[PAPER], inputs=[{'kind': 'claim', 'id': ARTIFACT}])
    artifact = ('claim', {'id': ARTIFACT, 'paper_id': PAPER, 'citation_id': SOURCE,
                          'statement': 'The reported baseline was 23 C.'})
    with pytest.raises(ValueError):
        compose_report(draft, [artifact], [paper()], [])
    foreign = source()
    foreign.paper_id = 'b' * 64
    with pytest.raises(ValueError):
        compose_report(draft, [artifact], [paper()], [foreign])
