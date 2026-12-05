import { useEffect, useState } from 'react';
import { BookOpen, Download, FlaskConical, Trash2 } from 'lucide-react';

type Paper = { id: string; title: string | null; filename: string; provenance: string };
type Gap = { id: string; scope: string[]; proposal: {research_question: string; hypothesis: string};
  citation_id: string; reviews: {decision: string}[] };
type Claim = { id: string; paper_id: string; citation_id: string; statement: string };
type Premise = { id: string; paper_id: string; page: number; section: string | null; quote: string };
type Plan = {id: string; previous_id: string | null; gap_id: string | null; created_at: string;
  stale: boolean; snapshot: {paper_ids: string[]; fields: Record<string, {text: string; kind: string}>;
    premises: Premise[]; source_ids: string[]; checklist: {field: string; state: string}[];
    suggestions: {field: string; text: string}[]; limitations: string[]};
  reviews: {decision: string; note: string}[]};
type Summary = {id: string; question: string; scope: string[]; stale: boolean; created_at: string};
type Props = {workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>; inspect: (id: string) => void};
const fields: [string, string][] = [
  ['problem', 'Problem and motivation'], ['objective', 'Research objective'],
  ['question', 'Testable research question'], ['hypothesis', 'Hypothesis or expected outcome'],
  ['method', 'Proposed procedure'], ['datasets', 'Datasets and access checks'],
  ['variables', 'Independent and dependent variables'], ['baselines', 'Comparison baselines'],
  ['controls', 'Control conditions'], ['metrics', 'Evaluation metrics and decision rule'],
  ['confounding', 'Potential confounders'], ['ablations', 'Ablation design'],
  ['reproduction', 'Reproducibility requirements'], ['resources', 'Resource considerations'],
  ['failure_modes', 'Failure modes and limitations'], ['ethics', 'Ethical and access considerations'],
  ['assumptions', 'Factual assumptions to verify'],
];
const label = (value: string) => value.replaceAll('_', ' ');
const safeMarkdown = (value: string) => value.replace(/[\r\n]+/g, ' ').replaceAll('&', '&amp;')
  .replaceAll('<', '&lt;').replaceAll('>', '&gt;').replace(/([\\`*_{}\[\]()#+.!|~-])/g, '\\$1');
const primaryFields = new Set(['problem', 'objective', 'question', 'hypothesis', 'method', 'datasets',
  'variables', 'baselines', 'controls', 'metrics', 'reproduction']);

export default function ExperimentPlans({workspace, papers, api, inspect}: Props) {
  const base = `/api/cloud/workspaces/${workspace}`;
  const [gaps, setGaps] = useState<Gap[]>([]);
  const [claims, setClaims] = useState<Claim[]>([]);
  const [history, setHistory] = useState<Summary[]>([]);
  const [active, setActive] = useState<Plan | null>(null);
  const [gapId, setGapId] = useState('');
  const [previousId, setPreviousId] = useState('');
  const [scope, setScope] = useState<string[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [premiseIds, setPremiseIds] = useState<string[]>([]);
  const [decision, setDecision] = useState('changes_requested');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const paperName = (id: string) => papers.find(item => item.id === id)?.title ||
    papers.find(item => item.id === id)?.filename || 'Research paper';
  const fieldEditor = ([key, name]: [string, string]) => <label key={key}>{name}
    <textarea maxLength={900} value={values[key] || ''}
      onChange={event => setValues(old => ({...old, [key]: event.target.value}))}/></label>;
  const refresh = async () => {
    const [saved, gapRows, graph] = await Promise.all([
      api<Summary[]>(`${base}/experiment-plans`), api<Gap[]>(`${base}/research-gaps`),
      api<{claims: Claim[]}>(`${base}/claim-graph`)]);
    setHistory(saved); setGaps(gapRows); setClaims(graph.claims);
  };
  useEffect(() => { void refresh().catch(error => setMessage(String(error))); }, [workspace]);
  const open = async (id: string, revise = false) => {
    setBusy(true); setMessage('');
    try {
      const item = await api<Plan>(`${base}/experiment-plans/${id}`); setActive(item);
      if (revise) {
        setPreviousId(id); setGapId(''); setScope(item.snapshot.paper_ids);
        setValues(Object.fromEntries(Object.entries(item.snapshot.fields).map(([key, value]) => [key, value.text])));
        setPremiseIds(item.snapshot.source_ids);
      }
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const save = async () => {
    setBusy(true); setMessage('');
    try {
      const result = await api<{id: string}>(`${base}/experiment-plans`, 'POST', {
        paper_ids: scope, gap_id: previousId ? null : gapId || null, previous_id: previousId || null,
        fields: Object.fromEntries(Object.entries(values).filter(([, value]) => value.trim()).map(([key, value]) => [key, value.trim()])),
        premise_ids: premiseIds,
      });
      await refresh(); await open(result.id); setPreviousId('');
      setMessage('Versioned experiment design saved with exact source premises.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const review = async () => {
    if (!active || !note.trim()) return;
    setBusy(true); setMessage('');
    try {
      await api(`${base}/experiment-plans/${active.id}/reviews`, 'POST', {decision, note: note.trim()});
      await open(active.id); await refresh(); setNote(''); setMessage('Design review saved.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const remove = async (id: string) => {
    if (!window.confirm('Delete this plan and any revisions based on it?')) return;
    setBusy(true); setMessage('');
    try { await api(`${base}/experiment-plans/${id}`, 'DELETE'); if (active?.id === id) setActive(null);
      await refresh(); setMessage('Experiment plan deleted.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const exportMarkdown = () => {
    if (!active) return;
    const title = active.snapshot.fields.question?.text || 'Experiment plan';
    const lines = [`# ${safeMarkdown(title)}`, '', 'Status: Proposed design; no experiment executed.', '',
      ...fields.flatMap(([key, name]) => active.snapshot.fields[key] ?
        [`## ${name}`, '', safeMarkdown(active.snapshot.fields[key].text), '',
          `Source status: ${label(active.snapshot.fields[key].kind)}.`, ''] : []),
      '## Design checklist', '', ...active.snapshot.checklist.map(item => `- ${label(item.field)}: ${label(item.state)}`), '',
      '## Verified source premises', '', ...active.snapshot.premises.map(item =>
        `- ${safeMarkdown(paperName(item.paper_id))}, p. ${item.page}${item.section ? `, ${safeMarkdown(item.section)}` : ''}: “${safeMarkdown(item.quote)}”`), '',
      '## Limitations', '', ...active.snapshot.limitations.map(item => `- ${safeMarkdown(item)}`), ''];
    const url = URL.createObjectURL(new Blob([lines.join('\n')], {type: 'text/markdown'}));
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'experiment-plan.md';
    anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <section className="analysis-page experiment-plans"><div className="page-intro compact"><div>
    <p className="eyebrow">DESIGN BEFORE RESULTS</p><h1>Experiment planning</h1>
    <p>Turn a reviewed research gap or your own question into a testable design. Every saved plan retains its exact source premises; proposed outcomes remain unverified.</p>
  </div></div><p role="status">{message}</p>
    <section className="claim-panel"><h2>Design a study</h2>
      {previousId && <p>Revising saved plan {previousId.slice(0, 8)}. Original scope and premises remain attached.</p>}
      <label>Reviewed gap<select aria-label="Reviewed research gap" value={gapId} disabled={Boolean(previousId)}
        onChange={event => { const id = event.target.value; setGapId(id);
          const gap = gaps.find(item => item.id === id);
          if (gap) { setScope(gap.scope); setValues({question: gap.proposal.research_question,
            problem: gap.proposal.hypothesis}); setPremiseIds([gap.citation_id]); }
        }}><option value="">Use a researcher question</option>
        {gaps.filter(item => ['approve_within_scope', 'narrow_scope'].includes(item.reviews[0]?.decision))
          .map(item => <option key={item.id} value={item.id}>{item.proposal.research_question}</option>)}</select></label>
      <fieldset disabled={Boolean(gapId || previousId)}><legend>Verified papers in scope</legend>
        {papers.filter(paper => paper.provenance === 'server_verified').map(paper => <label className="selection-row" key={paper.id}><input type="checkbox"
          checked={scope.includes(paper.id)} disabled={!scope.includes(paper.id) && scope.length >= 4}
          onChange={event => setScope(rows => event.target.checked ? [...rows, paper.id] : rows.filter(id => id !== paper.id))}/>
          {paperName(paper.id)}</label>)}</fieldset>
      <div className="claim-context-grid">{fields.filter(([key]) => primaryFields.has(key)).map(fieldEditor)}</div>
      <details className="experiment-optional"><summary>Confounders, ablations and other design factors</summary>
        <div className="claim-context-grid">{fields.filter(([key]) => !primaryFields.has(key)).map(fieldEditor)}</div>
      </details>
      <fieldset><legend>Exact premise passages from saved claims</legend>
        {claims.filter(claim => scope.includes(claim.paper_id)).map(claim => <label className="selection-row" key={claim.id}>
          <input type="checkbox" checked={premiseIds.includes(claim.citation_id)}
            disabled={!premiseIds.includes(claim.citation_id) && premiseIds.length >= 8}
            onChange={event => setPremiseIds(rows => event.target.checked ? [...rows, claim.citation_id]
              : rows.filter(id => id !== claim.citation_id))}/>{paperName(claim.paper_id)} · {claim.statement.slice(0, 150)}</label>)}
      </fieldset>
      <button className="button primary" disabled={busy || !scope.length || !values.question?.trim()}
        onClick={() => void save()}><FlaskConical size={16}/> Save versioned design</button>
      {previousId && <button className="button quiet" onClick={() => { setPreviousId(''); setValues({}); setPremiseIds([]); setScope([]); }}>Start a new plan</button>}
    </section>
    <section className="claim-panel"><h2>Saved designs</h2>
      {!history.length && <p>No experiment plans yet. A reviewed gap and exact premise make a strong starting point.</p>}
      {history.map(item => <article className="comparison-card" key={item.id}>
        <h3>{item.question}</h3><p>{item.scope.map(paperName).join(' · ')} · {new Date(item.created_at).toLocaleString()}</p>
        {item.stale && <p className="notice warning">The source gap changed. Review a new version before approval.</p>}
        <div className="report-actions"><button className="button secondary" onClick={() => void open(item.id)}>Open plan</button>
          <button className="button quiet" onClick={() => void open(item.id, true)}>Revise</button>
          <button className="icon-button" aria-label="Delete experiment plan" onClick={() => void remove(item.id)}><Trash2 size={16}/></button></div>
      </article>)}
    </section>
    {active && <section className="claim-panel"><h2>{active.snapshot.fields.question?.text}</h2>
      {active.stale && <p className="notice warning">The source gap review changed; save a new revision.</p>}
      <p>{active.snapshot.limitations.join(' ')}</p>
      {fields.filter(([key]) => active.snapshot.fields[key]).map(([key, name]) => <section key={key}>
        <h3>{name}</h3><p>{active.snapshot.fields[key].text}</p><small>{label(active.snapshot.fields[key].kind)}</small></section>)}
      <h3>Design checklist</h3><ul>{active.snapshot.checklist.map(item => <li key={item.field}>
        {label(item.field)} · {label(item.state)}</li>)}</ul>
      <h3>Exact source premises</h3>{active.snapshot.premises.map(item => <article className="claim-candidate" key={item.id}>
        <small>{paperName(item.paper_id)} · p. {item.page}{item.section ? ` · ${item.section}` : ''}</small>
        <blockquote>{item.quote}</blockquote><button className="text-link" onClick={() => inspect(item.id)}>
          <BookOpen size={15}/> Inspect original PDF</button></article>)}
      <button className="button secondary" onClick={exportMarkdown}><Download size={16}/> Export Markdown design</button>
      <div className="stress-review"><h3>Researcher review</h3>
        <select aria-label="Plan review decision" value={decision} onChange={event => setDecision(event.target.value)}>
          <option value="changes_requested">Changes requested</option><option value="approve_design">Approve design</option>
          <option value="reject_design">Reject design</option></select>
        <label>Review rationale<textarea maxLength={800} value={note} onChange={event => setNote(event.target.value)}/></label>
        <button className="button secondary" disabled={busy || active.stale || !note.trim()} onClick={() => void review()}>Save review</button>
        {active.reviews.map((item, index) => <p key={index}>{label(item.decision)} · {item.note}</p>)}
      </div></section>}
  </section>;
}
