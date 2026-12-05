import { useEffect, useState } from 'react';
import { BookOpen, Plus, Trash2 } from 'lucide-react';

type Paper = { id: string; title: string | null; filename: string; authors: string | null };
type Entry = { text: string; kind: string; citations: { id: string; page: number; section: string | null; quote: string }[] };
type Matrix = { scope: string[]; papers: { id: string; title: string; authors: string | null }[];
  rows: { key: string; label: string; cells: { paper_id: string; state: string; entries: Entry[] }[] }[];
  comparisons: { left_id: string; right_id: string; result: { relationship: string; explanation: string;
    limitation: string; left_citation_id: string; right_citation_id: string } }[];
  sampled: { claims: number; candidate_pairs_considered: number }; interpretation: string };
type Summary = { id: string; scope: string[]; papers: { id: string; title: string }[]; dimensions: number;
  created_at: string; reviews: { decision: string; note: string }[] };
type Dependencies = { nodes: { id: string; kind: string; citation_id?: string }[];
  edges: { child: string; parent: string; role: string }[]; truncated: boolean; limitation: string };
type Props = { workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>; inspect: (id: string) => void };
const dimensions = ['objectives', 'methods', 'datasets', 'architecture', 'metrics', 'results', 'limitations', 'claims'];

export default function ScientificSynthesis({ workspace, papers, api, inspect }: Props) {
  const base = `/api/cloud/workspaces/${workspace}/scientific-syntheses`;
  const [scope, setScope] = useState<string[]>([]);
  const [selected, setSelected] = useState<string[]>(dimensions);
  const [summaries, setSummaries] = useState<Summary[]>([]);
  const [active, setActive] = useState<{id: string; payload: Matrix} | null>(null);
  const [dependencies, setDependencies] = useState<Dependencies | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [decisions, setDecisions] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const refresh = async () => setSummaries(await api<Summary[]>(base));
  useEffect(() => { void refresh().catch(error => setMessage(String(error))); }, [workspace]);
  const run = async () => {
    setBusy(true); setMessage('');
    try {
      const saved = await api<{id: string; payload: Matrix}>(base, 'POST',
        { paper_ids: scope, dimensions: selected });
      setActive(saved); await refresh();
      setDependencies(await api<Dependencies>(`/api/cloud/workspaces/${workspace}/scientific-dependencies`));
      setMessage('Evidence matrix saved in this workspace.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const open = async (id: string) => {
    setBusy(true); setMessage('');
    try { setActive(await api<{id: string; payload: Matrix}>(`${base}/${id}`));
      setDependencies(await api<Dependencies>(`/api/cloud/workspaces/${workspace}/scientific-dependencies`)); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const review = async (id: string) => {
    const note = notes[id]?.trim(); if (!note) return;
    setBusy(true); setMessage('');
    try {
      await api(`${base}/${id}/reviews`, 'POST', { decision: decisions[id] || 'needs_review', note });
      await refresh(); setMessage('Synthesis review saved.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const remove = async (id: string) => {
    if (!window.confirm('Delete this saved synthesis and its reviews?')) return;
    setBusy(true); setMessage('');
    try { await api(`${base}/${id}`, 'DELETE'); if (active?.id === id) setActive(null);
      await refresh(); setMessage('Synthesis removed.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const title = (id: string) => papers.find(paper => paper.id === id)?.title ||
    papers.find(paper => paper.id === id)?.filename || 'Research paper';
  return <section className="analysis-page synthesis-page"><div className="page-intro compact"><div>
    <p className="eyebrow">BOUNDED SCIENTIFIC MATRIX</p><h1>Multi-paper synthesis</h1>
    <p>Compare exact source passages and saved claims across selected private papers. Missing evidence and uncertain relationships remain visible.</p>
  </div></div><div className="selection-table"><div className="table-heading">Choose two to four verified papers</div>
    {papers.map(paper => <label className="selection-row" key={paper.id}><input type="checkbox"
      checked={scope.includes(paper.id)} disabled={!scope.includes(paper.id) && scope.length >= 4}
      onChange={event => setScope(rows => event.target.checked ? [...rows, paper.id] : rows.filter(id => id !== paper.id))}/>
      {paper.title || paper.filename}</label>)}
    <div className="table-heading">Compare dimensions</div><div className="synthesis-dimensions">
      {dimensions.map(dimension => <label key={dimension}><input type="checkbox" checked={selected.includes(dimension)}
        onChange={event => setSelected(rows => event.target.checked ? [...rows, dimension] : rows.filter(item => item !== dimension))}/>
        {dimension}</label>)}</div>
    <button className="button primary" disabled={busy || scope.length < 2 || !selected.length} onClick={() => void run()}>
      <Plus size={16}/> Build and save synthesis</button></div><p role="status">{message}</p>
    <div className="comparison-results">{summaries.map(item => <article className="comparison-card" key={item.id}>
      <h2>{item.papers.map(paper => paper.title).join(' · ')}</h2><p>{item.dimensions} dimensions · {new Date(item.created_at).toLocaleString()}</p>
      <button className="button secondary" disabled={busy} onClick={() => void open(item.id)}>Open evidence matrix</button>
      <button className="button quiet" disabled={busy} onClick={() => void remove(item.id)}><Trash2 size={15}/> Delete</button>
      <label>Review note<input maxLength={600} value={notes[item.id] || ''}
        onChange={event => setNotes(rows => ({...rows, [item.id]: event.target.value}))}/></label>
      <select aria-label="Synthesis review decision" value={decisions[item.id] || 'needs_review'}
        onChange={event => setDecisions(rows => ({...rows, [item.id]: event.target.value}))}>
        {['needs_review', 'confirmed_within_scope', 'reject'].map(value => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select>
      <button className="button secondary" disabled={busy || !notes[item.id]?.trim()} onClick={() => void review(item.id)}>Save review</button>
      {item.reviews.map((event, index) => <p key={index}>{event.decision.replaceAll('_', ' ')} · {event.note}</p>)}
    </article>)}</div>
    {active && <section className="synthesis-matrix"><h2>Saved evidence matrix</h2><p>{active.payload.interpretation}</p>
      <p>{active.payload.sampled.claims} saved claims sampled · {active.payload.sampled.candidate_pairs_considered} candidate pairs considered</p>
      {dependencies && <details><summary>Evidence dependencies</summary><p>{dependencies.limitation}
        {dependencies.truncated ? ' This view reached its display limit.' : ''}</p><ul>
        {dependencies.edges.filter(edge => edge.child === `synthesis:${active.id}` && edge.role === 'exact_matrix_evidence')
          .map(edge => { const source = dependencies.nodes.find(node => node.id === edge.parent);
            return <li key={edge.parent}><button className="text-link" onClick={() => source?.citation_id && inspect(source.citation_id)}>
              <BookOpen size={14}/> Inspect exact matrix source</button></li>; })}</ul></details>}
      {active.payload.rows.map(row => <section className="synthesis-dimension" key={row.key}><h3>{row.label}</h3>
        <div className="synthesis-cells">{row.cells.map(cell => <article key={cell.paper_id}><h4>{title(cell.paper_id)}</h4>
          {cell.entries.length ? cell.entries.map((entry, index) => <div className="synthesis-entry" key={index}>
            <p>{entry.text}</p><small>{entry.kind.replaceAll('_', ' ')}</small>
            {entry.citations.map(source => <button className="text-link" key={source.id}
              onClick={() => inspect(source.id)}><BookOpen size={14}/> Inspect p. {source.page}{source.section ? ` · ${source.section}` : ''}</button>)}
          </div>) : <p>No sampled evidence for this dimension.</p>}</article>)}</div></section>)}
      <h3>Cross-paper context assessments</h3>{active.payload.comparisons.length ? active.payload.comparisons.map((item, index) =>
        <article className="comparison-card" key={index}><b>{item.result.relationship.replaceAll('_', ' ')}</b>
          <p>{item.result.explanation}</p><p>{item.result.limitation}</p><div className="report-actions">
          <button className="text-link" onClick={() => inspect(item.result.left_citation_id)}>Inspect first source</button>
          <button className="text-link" onClick={() => inspect(item.result.right_citation_id)}>Inspect second source</button>
          </div></article>) : <p>No sufficiently related saved claim pairs were found across these papers.</p>}
    </section>}</section>;
}
