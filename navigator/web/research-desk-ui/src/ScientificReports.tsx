import { useEffect, useState } from 'react';
import { BookOpen, Download, FileText } from 'lucide-react';

type Paper = {id: string; title: string | null; filename: string; provenance: string};
type Kind = 'claim' | 'comparison' | 'gap' | 'challenge' | 'synthesis' | 'stress' |
  'experiment' | 'literature' | 'workflow';
type Input = {kind: Kind; id: string};
type Artifact = {id: string; statement?: string; proposal?: {hypothesis?: string};
  conclusion?: string; question?: string; definition?: {title?: string}};
type Citation = {id: string; paper_id: string; page: number; section: string | null; quote: string};
type Section = {kind: Kind; label: string; id: string; summary: string; review_state: string;
  record: Record<string, unknown>; citation_ids: string[]};
type Snapshot = {title: string; objective: string; interpretation: string; paper_ids: string[];
  papers: {id: string; title: string}[]; sections: Section[]; citations: Citation[];
  limitations: string[]; uncertainty: string; dependencies: {artifact_kind: Kind; citation_ids: string[]}[]};
type Report = {id: string; revision: number; stale?: boolean; snapshot: Snapshot; inputs: Input[]; paper_ids: string[];
  reviews: {decision: string; note: string; created_at: string}[]};
type Summary = {id: string; title: string; revision: number; source_count: number};
type Props = {workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>; inspect: (id: string) => void};
const kinds: Kind[] = ['claim','comparison','gap','challenge','synthesis','stress','experiment','literature','workflow'];
const endpoints: Record<Exclude<Kind,'literature'>, string> = {
  claim: 'claim-graph', comparison: 'claim-comparison-runs', gap: 'research-gaps',
  challenge: 'research-gap-challenges', synthesis: 'scientific-syntheses',
  stress: 'scientific-stress', experiment: 'experiment-plans', workflow: 'research-workflows'};
const label = (value: string) => value.replaceAll('_', ' ').replace(/^./, first => first.toUpperCase());
const object = (value: unknown): Record<string, unknown> => value && typeof value === 'object' && !Array.isArray(value)
  ? value as Record<string, unknown> : {};
const array = (value: unknown): unknown[] => Array.isArray(value) ? value : [];
const words = (value: unknown) => typeof value === 'string' || typeof value === 'number' ? String(value) : '';
function detailLines(section: Section): string[] {
  const record = object(section.record);
  if (section.kind === 'synthesis') return array(record.rows).flatMap(row => {
    const item = object(row);
    return array(item.cells).flatMap(cell => array(object(cell).entries).map(entry =>
      `${words(item.label)} · ${words(object(cell).paper_id).slice(0, 8)}: ${words(object(entry).text)}`));
  }).filter(Boolean).slice(0, 40);
  if (section.kind === 'experiment') return Object.entries(object(record.fields)).map(([key,value]) =>
    `${label(key)}: ${words(object(value).text)}`).filter(line => !line.endsWith(': '));
  if (section.kind === 'literature') return array(record.reported_extractions).map(entry => {
    const item = object(entry); return `${words(item.field)} · ${words(item.quality)} quality: ${words(item.quote)}`;
  }).slice(0, 30);
  if (section.kind === 'workflow') return array(record.progress).map(step => {
    const item = object(step); return `${label(words(item.id))}: ${label(words(item.state))}`;
  });
  if (section.kind === 'stress') return array(record.reviews).map(review =>
    `${label(words(object(review).outcome))}: ${words(object(review).note)}`).slice(0, 8);
  if (section.kind === 'challenge') return [`${words(record.candidate_count)} exact candidates · ${label(words(record.status))}`];
  return Object.entries(record).filter(([,value]) => typeof value === 'string' || typeof value === 'number')
    .map(([key,value]) => `${label(key)}: ${words(value)}`).slice(0, 16);
}

export default function ScientificReports({workspace, papers, api, inspect}: Props) {
  const base = `/api/cloud/workspaces/${workspace}/scientific-reports`;
  const [history, setHistory] = useState<Summary[]>([]);
  const [active, setActive] = useState<Report | null>(null);
  const [title, setTitle] = useState('');
  const [objective, setObjective] = useState('');
  const [interpretation, setInterpretation] = useState('');
  const [scope, setScope] = useState<string[]>([]);
  const [inputs, setInputs] = useState<Input[]>([]);
  const [previous, setPrevious] = useState<string | null>(null);
  const [kind, setKind] = useState<Kind>('claim');
  const [choices, setChoices] = useState<Artifact[]>([]);
  const [selected, setSelected] = useState('');
  const [reviewNote, setReviewNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const refresh = async () => setHistory(await api<Summary[]>(base));
  useEffect(() => { void refresh().catch(error => setMessage(String(error))); }, [workspace]);
  const open = async (id: string) => { const saved = await api<Report>(`${base}/${id}`); setActive(saved); await refresh(); };
  const act = async (action: () => Promise<void>) => {
    setBusy(true); setMessage('');
    try { await action(); } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const load = () => act(async () => {
    let rows: Artifact[];
    if (kind === 'literature') {
      const reviews = await api<{id: string}[]>(`/api/cloud/workspaces/${workspace}/literature-reviews`);
      const details = await Promise.all(reviews.slice(0, 20).map(row => api<{syntheses: Artifact[]}>(
        `/api/cloud/workspaces/${workspace}/literature-reviews/${row.id}`)));
      rows = details.flatMap(item => item.syntheses);
    } else {
      const result = await api<Artifact[] | {claims: Artifact[]}>(
        `/api/cloud/workspaces/${workspace}/${endpoints[kind]}`);
      rows = Array.isArray(result) ? result : result.claims;
    }
    setChoices(rows); setSelected('');
  });
  const save = () => act(async () => {
    const created = await api<{id: string}>(base, 'POST', {title, objective, interpretation,
      paper_ids: scope, inputs, previous_id: previous});
    await open(created.id); setPrevious(null); setMessage('Versioned scientific report saved with exact current citations.');
  });
  const revise = () => {
    if (!active) return;
    setTitle(active.snapshot.title); setObjective(active.snapshot.objective);
    setInterpretation(active.snapshot.interpretation); setScope(active.paper_ids);
    setInputs(active.inputs); setPrevious(active.id);
    setMessage('Editing a new revision. Review sources again before saving.');
  };
  const review = (decision: 'reviewed' | 'request_revision') => act(async () => {
    if (!active) return;
    await api(`${base}/${active.id}/reviews`, 'POST', {decision, note: reviewNote.trim()});
    await open(active.id); setReviewNote(''); setMessage('Researcher report decision saved.');
  });
  return <section className="analysis-page scientific-reports"><div className="page-intro compact"><div>
    <p className="eyebrow">SOURCE RESOLVED REPORTING</p><h1>Scientific reports</h1>
    <p>Compose current saved findings into a report with contradictions, gaps, uncertainty, evidence dependencies and proposed experiments. Every cited passage opens in the private reader.</p>
  </div></div>{message && <p className="notice" role="status">{message}</p>}
    <section className="claim-panel"><h2>{previous ? 'Create report revision' : 'Compose report'}</h2>
      <div className="review-form"><label>Report title<input value={title} maxLength={180}
        onChange={event => setTitle(event.target.value)}/></label>
        <label>Research objective<textarea value={objective} maxLength={600}
          onChange={event => setObjective(event.target.value)}/></label>
        <label>Researcher interpretation<textarea value={interpretation} maxLength={2400}
          onChange={event => setInterpretation(event.target.value)}/></label></div>
      <fieldset><legend>Verified report papers · up to five</legend>{papers.filter(paper => paper.provenance === 'server_verified').map(paper =>
        <label className="selection-row" key={paper.id}><input type="checkbox" checked={scope.includes(paper.id)}
          disabled={!scope.includes(paper.id) && scope.length >= 5}
          onChange={event => setScope(old => event.target.checked ? [...old, paper.id] : old.filter(id => id !== paper.id))}/>
          {paper.title || paper.filename}</label>)}</fieldset>
      <div className="review-form"><label>Saved finding type<select value={kind}
        onChange={event => { setKind(event.target.value as Kind); setChoices([]); setSelected(''); }}>
        {kinds.map(value => <option key={value} value={value}>{label(value)}</option>)}</select></label>
        <button className="button secondary" disabled={busy} onClick={() => void load()}>Load saved findings</button>
        <label>Finding<select value={selected} onChange={event => setSelected(event.target.value)}>
          <option value="">Select a current saved artifact</option>{choices.map(row => <option key={row.id} value={row.id}>
            {(row.statement || row.proposal?.hypothesis || row.conclusion || row.question || row.definition?.title || row.id).slice(0, 120)}</option>)}</select></label>
        <button className="button secondary" disabled={!selected || inputs.length >= 12} onClick={() => {
          if (!inputs.some(item => item.kind === kind && item.id === selected)) setInputs(old => [...old,{kind,id:selected}]);
        }}>Add finding</button></div>
      <p>{inputs.length} selected findings{previous ? ' · revising an earlier report' : ''}</p>
      {inputs.map(item => <button className="button secondary" key={`${item.kind}:${item.id}`}
        onClick={() => setInputs(old => old.filter(row => row !== item))}>{label(item.kind)} · {item.id.slice(0, 8)} ×</button>)}
      <div className="report-actions"><button className="button primary" disabled={busy || title.trim().length < 3 ||
        objective.trim().length < 6 || !scope.length || !inputs.length} onClick={() => void save()}>
        <FileText size={16}/> Save scientific report</button></div>
    </section>
    <section className="claim-panel"><h2>Saved scientific reports</h2>{!history.length && <p>No scientific reports saved yet.</p>}
      {history.map(item => <article className="comparison-card" key={item.id}><h3>{item.title}</h3>
        <p>Revision {item.revision} · {item.source_count} exact sources</p>
        <button className="button secondary" onClick={() => void act(() => open(item.id))}>Open report</button></article>)}
    </section>
    {active && <section className="claim-panel"><h2>{active.snapshot.title}</h2>
      <p>Revision {active.revision} · {active.snapshot.objective}</p>
      {active.stale && <p className="notice warning">A saved finding or review changed. Create a fresh revision before exporting this report.</p>}
      <p>Scope: {active.snapshot.papers.map(paper => paper.title).join(' · ')}</p>
      {active.snapshot.sections.map(section => <article className="comparison-card" key={`${section.kind}:${section.id}`}>
        <h3>{section.label}</h3><p>{section.summary}</p><p>Researcher review: {section.review_state}</p>
        {detailLines(section).length > 0 && <ul>{detailLines(section).map((line,index) => <li key={index}>{line}</li>)}</ul>}
        {section.citation_ids.map(id => { const citation = active.snapshot.citations.find(row => row.id === id);
          return citation && <button className="text-link" key={id} onClick={() => inspect(id)}>
            <BookOpen size={14}/> {citation.section || 'Source'} · p. {citation.page}</button>; })}
      </article>)}
      <article className="comparison-card"><h3>Evidence dependencies</h3>
        <p>{active.snapshot.dependencies.length} source-linked artifact groups · {active.snapshot.citations.length} exact passages</p>
        <ul>{active.snapshot.dependencies.map((item,index) => <li key={index}>
          {label(item.artifact_kind)} depends on {item.citation_ids.length} stored passages</li>)}</ul></article>
      <article className="comparison-card"><h3>Uncertainty and limitations</h3><p>{active.snapshot.uncertainty}</p>
        <ul>{active.snapshot.limitations.map((text,index) => <li key={index}>{text}</li>)}</ul></article>
      <article className="comparison-card"><h3>Researcher interpretation</h3>
        <p>{active.snapshot.interpretation || 'No interpretation recorded.'}</p></article>
      <div className="report-actions"><button className="button secondary" onClick={revise}>Create revision</button>
        {(['md','html','json','csv','bib','ris'] as const).map(format => <a className="button secondary" key={format}
          href={active.stale ? undefined : `${base}/${active.id}/exports/${format}`}
          aria-disabled={active.stale || undefined} download={`scientific-report.${format}`}>
          <Download size={14}/> {format.toUpperCase()}</a>)}</div>
      <div className="review-form"><label>Report review note<textarea value={reviewNote} maxLength={800}
        onChange={event => setReviewNote(event.target.value)}/></label></div>
      <div className="report-actions"><button className="button primary" disabled={busy || !reviewNote.trim()}
        onClick={() => void review('reviewed')}>Mark reviewed</button>
        <button className="button secondary" disabled={busy || !reviewNote.trim()}
          onClick={() => void review('request_revision')}>Request revision</button></div>
      <details><summary>Review history</summary>{active.reviews.map((item,index) => <p key={index}>
        {item.created_at} · {label(item.decision)} · {item.note}</p>)}</details>
    </section>}
  </section>;
}
