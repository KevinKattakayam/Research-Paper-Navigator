import { useEffect, useState } from 'react';
import { BookOpen, ClipboardCheck, RotateCcw } from 'lucide-react';

type Paper = {id: string; title: string | null; filename: string; provenance: string};
type Stage = 'claim' | 'gap' | 'challenge' | 'synthesis' | 'stress' | 'experiment';
type Progress = {id: Stage; depends_on: Stage[]; state: string; artifact_id: string | null;
  citation_ids: string[]; decision: string | null; attempts: number; ready: boolean};
type Workflow = {id: string; definition: {title: string; objective: string; paper_ids: string[]};
  status: string; revision: number; progress: Progress[];
  events: {stage: Stage | null; event: string; detail: string | null; created_at: string}[]};
type Summary = {id: string; definition: {title: string}; status: string; completed_steps: number};
type Artifact = {id: string; statement?: string; proposal?: {hypothesis?: string};
  conclusion?: string; question?: string; source_ids?: string[]};
type Props = {workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>; inspect: (id: string) => void};
const endpoints: Record<Stage, string> = {claim: 'claim-graph', gap: 'research-gaps',
  challenge: 'research-gap-challenges', synthesis: 'scientific-syntheses',
  stress: 'scientific-stress', experiment: 'experiment-plans'};
const label = (value: string) => value.replaceAll('_', ' ').replace(/^./, first => first.toUpperCase());

export default function ResearchWorkflows({workspace, papers, api, inspect}: Props) {
  const base = `/api/cloud/workspaces/${workspace}/research-workflows`;
  const [history, setHistory] = useState<Summary[]>([]);
  const [active, setActive] = useState<Workflow | null>(null);
  const [title, setTitle] = useState('');
  const [objective, setObjective] = useState('');
  const [scope, setScope] = useState<string[]>([]);
  const [choices, setChoices] = useState<Record<string, Artifact[]>>({});
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const refresh = async () => setHistory(await api<Summary[]>(base));
  useEffect(() => { void refresh().catch(error => setMessage(String(error))); }, [workspace]);
  const open = async (id: string) => { const item = await api<Workflow>(`${base}/${id}`); setActive(item); await refresh(); };
  const act = async (task: () => Promise<void>) => {
    setBusy(true); setMessage('');
    try { await task(); } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const create = () => act(async () => {
    const item = await api<{id: string}>(base, 'POST', {title, objective, paper_ids: scope});
    await open(item.id); setMessage('Workflow saved. Attach existing source-backed research artifacts in order.');
  });
  const load = (stage: Stage) => act(async () => {
    const result = await api<Artifact[] | {claims: Artifact[]}>(
      `/api/cloud/workspaces/${workspace}/${endpoints[stage]}`);
    setChoices(old => ({...old, [stage]: Array.isArray(result) ? result : result.claims}));
  });
  const checkpoint = (stage: Stage) => act(async () => {
    if (!active) return;
    await api(`${base}/${active.id}/checkpoints`, 'POST', {stage,
      artifact_id: selected[stage], expected_revision: active.revision});
    await open(active.id); setMessage('Exact source checkpoint saved for researcher review.');
  });
  const decide = (stage: Stage, decision: 'approve' | 'request_changes') => act(async () => {
    if (!active) return;
    await api(`${base}/${active.id}/decisions`, 'POST', {stage, decision,
      note: notes[stage]?.trim(), expected_revision: active.revision});
    await open(active.id); setMessage('Researcher decision saved in workflow history.');
  });
  return <section className="analysis-page research-workflows"><div className="page-intro compact"><div>
    <p className="eyebrow">PERSISTENT RESEARCH PROGRESS</p><h1>Research workflows</h1>
    <p>Connect existing claims, gap investigations, challenge evidence, synthesis, stress tests and experiment plans. Each checkpoint retains exact citations and needs researcher approval.</p>
  </div></div>{message && <p className="notice" role="status">{message}</p>}
    <section className="claim-panel"><h2>Create workflow</h2><div className="review-form">
      <label>Title<input value={title} maxLength={160} onChange={event => setTitle(event.target.value)}/></label>
      <label>Research objective<textarea value={objective} maxLength={450}
        onChange={event => setObjective(event.target.value)}/></label></div>
      <fieldset><legend>Verified papers · up to four</legend>{papers.filter(paper => paper.provenance === 'server_verified').map(paper =>
        <label className="selection-row" key={paper.id}><input type="checkbox" checked={scope.includes(paper.id)}
          disabled={!scope.includes(paper.id) && scope.length >= 4}
          onChange={event => setScope(old => event.target.checked ? [...old, paper.id] : old.filter(id => id !== paper.id))}/>
          {paper.title || paper.filename}</label>)}</fieldset>
      <button className="button primary" disabled={busy || title.trim().length < 3 || objective.trim().length < 6 || !scope.length}
        onClick={() => void create()}><ClipboardCheck size={16}/> Create workflow</button>
    </section>
    <section className="claim-panel"><h2>Saved workflows</h2>{!history.length && <p>No workflows saved yet.</p>}
      {history.map(item => <article className="comparison-card" key={item.id}><h3>{item.definition.title}</h3>
        <p>{item.completed_steps} of 6 checkpoints approved · {label(item.status)}</p>
        <button className="button secondary" onClick={() => void act(() => open(item.id))}>Resume workflow</button>
      </article>)}</section>
    {active && <section className="claim-panel"><h2>{active.definition.title}</h2>
      <p>{active.definition.objective} · {label(active.status)} · revision {active.revision}</p>
      {active.progress.map(step => <article className="comparison-card" key={step.id}>
        <h3>{label(step.id)} <small>· {label(step.state)} · attempt {step.attempts}/3</small></h3>
        <p>Depends on: {step.depends_on.length ? step.depends_on.map(label).join(', ') : 'Selected papers'}</p>
        {step.artifact_id && <p>Saved artifact: {step.artifact_id}</p>}
        {step.citation_ids.map(id => <button className="text-link" key={id} onClick={() => inspect(id)}>
          <BookOpen size={14}/> Inspect exact source {id.slice(-12)}</button>)}
        {step.ready && active.status !== 'completed' && active.status !== 'cancelled' &&
          step.state !== 'approved' && step.state !== 'awaiting_review' && step.attempts < 3 && <div className="review-form">
          <button className="button secondary" disabled={busy} onClick={() => void load(step.id)}>
            <RotateCcw size={15}/> Load saved {label(step.id)} artifacts</button>
          <label>Choose a saved artifact<select value={selected[step.id] || ''}
            onChange={event => setSelected(old => ({...old,[step.id]:event.target.value}))}>
            <option value="">Select current evidence</option>{(choices[step.id] || []).map(item => <option key={item.id} value={item.id}>
              {(item.statement || item.proposal?.hypothesis || item.conclusion || item.question || item.id).slice(0, 120)}</option>)}</select></label>
          <button className="button primary" disabled={busy || !selected[step.id]} onClick={() => void checkpoint(step.id)}>
            Save checkpoint</button></div>}
        {step.state === 'awaiting_review' && <div className="review-form">
          <label>Researcher rationale<textarea value={notes[step.id] || ''} maxLength={600}
            onChange={event => setNotes(old => ({...old,[step.id]:event.target.value}))}/></label>
          <div className="report-actions"><button className="button primary" disabled={busy || !notes[step.id]?.trim()}
            onClick={() => void decide(step.id,'approve')}>Approve checkpoint</button>
          <button className="button secondary" disabled={busy || !notes[step.id]?.trim()}
            onClick={() => void decide(step.id,'request_changes')}>Request changes</button></div></div>}
      </article>)}
      <details><summary>Workflow history</summary>{active.events.map((event,index) => <p key={index}>
        {event.created_at} · {event.stage ? `${label(event.stage)} · ` : ''}{label(event.event)} {event.detail}</p>)}</details>
    </section>}
  </section>;
}
