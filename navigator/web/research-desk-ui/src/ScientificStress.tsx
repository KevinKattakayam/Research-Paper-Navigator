import { useEffect, useState } from 'react';
import { BookOpen, FlaskConical, Trash2 } from 'lucide-react';

type Paper = { id: string; title: string | null; filename: string };
type Claim = { id: string; paper_id: string; statement: string; reviews: { decision: string }[] };
type Candidate = { citation_id: string; paper_id: string; page: number; quote: string; section: string | null;
  matched_terms: string[]; lane_cues: string[]; status: string };
type Stress = { claim_id: string; conclusion: string; anchor: { citation_id: string; page: number; quote: string };
  lanes: Record<string, Candidate[]>; source_ids: string[]; interpretation: string };
type Summary = { id: string; claim_id: string; conclusion: string; scope: string[]; created_at: string;
  reviews: { outcome: string; note: string; evidence_ids: string[] }[] };
type Props = { workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>; inspect: (id: string) => void };
const outcomes = ['requires_further_investigation', 'insufficient_evidence', 'requires_qualification',
  'partially_supported', 'supported_within_reviewed_evidence', 'conflicting_evidence_exists',
  'not_scientifically_comparable'];
const label = (value: string) => value.replaceAll('_', ' ');

export default function ScientificStress({ workspace, papers, api, inspect }: Props) {
  const base = `/api/cloud/workspaces/${workspace}`;
  const [claims, setClaims] = useState<Claim[]>([]);
  const [runs, setRuns] = useState<Summary[]>([]);
  const [claimId, setClaimId] = useState('');
  const [scope, setScope] = useState<string[]>([]);
  const [active, setActive] = useState<{id: string; payload: Stress} | null>(null);
  const [evidence, setEvidence] = useState<string[]>([]);
  const [outcome, setOutcome] = useState(outcomes[0]);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const refresh = async () => {
    const [graph, saved] = await Promise.all([api<{claims: Claim[]}>(`${base}/claim-graph`),
      api<Summary[]>(`${base}/scientific-stress`)]);
    setClaims(graph.claims.filter(item => item.reviews[0]?.decision !== 'rejected'));
    setRuns(saved);
  };
  useEffect(() => { void refresh().catch(error => setMessage(String(error))); }, [workspace]);
  const selected = claims.find(item => item.id === claimId);
  const run = async () => {
    if (!selected) return;
    setBusy(true); setMessage('');
    try {
      const saved = await api<{id: string; payload: Stress}>(`${base}/scientific-stress`, 'POST',
        {claim_id: claimId, paper_ids: [selected.paper_id, ...scope.filter(id => id !== selected.paper_id)].slice(0, 4)});
      setActive(saved); setEvidence([]); await refresh(); setMessage('Source-bounded stress run saved.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const open = async (id: string) => {
    setBusy(true); setMessage('');
    try { setActive(await api<{id: string; payload: Stress}>(`${base}/scientific-stress/${id}`)); setEvidence([]); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const review = async () => {
    if (!active || !note.trim()) return;
    setBusy(true); setMessage('');
    try {
      await api(`${base}/scientific-stress/${active.id}/reviews`, 'POST',
        {outcome, note: note.trim(), evidence_ids: evidence});
      await refresh(); setMessage('Researcher decision saved with the selected exact evidence.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const remove = async (id: string) => {
    if (!window.confirm('Delete this stress run and its researcher decisions?')) return;
    setBusy(true); setMessage('');
    try { await api(`${base}/scientific-stress/${id}`, 'DELETE'); if (active?.id === id) setActive(null);
      await refresh(); setMessage('Stress run removed.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const title = (id: string) => papers.find(paper => paper.id === id)?.title ||
    papers.find(paper => paper.id === id)?.filename || 'Research paper';
  return <section className="analysis-page scientific-stress"><div className="page-intro compact"><div>
    <p className="eyebrow">SCIENTIFIC CHALLENGE</p><h1>Stress test a claim</h1>
    <p>Search selected private papers for possible support, conflict, qualifications, alternatives and limitations. Passage matches require researcher interpretation.</p>
  </div></div><div className="selection-table"><div className="table-heading">Choose an exact saved claim</div>
    <select aria-label="Stress-test claim" value={claimId} onChange={event => { setClaimId(event.target.value); setScope([]); }}>
      <option value="">Choose a claim</option>{claims.map(claim => <option value={claim.id} key={claim.id}>
        {title(claim.paper_id)} · {claim.statement.slice(0, 110)}</option>)}</select>
    <div className="table-heading">Additional verified papers</div>{papers.filter(paper => paper.id !== selected?.paper_id)
      .map(paper => <label className="selection-row" key={paper.id}><input type="checkbox" checked={scope.includes(paper.id)}
        disabled={!scope.includes(paper.id) && scope.length >= 3}
        onChange={event => setScope(rows => event.target.checked ? [...rows, paper.id] : rows.filter(id => id !== paper.id))}/>
        {paper.title || paper.filename}</label>)}
    <button className="button primary" disabled={busy || !selected} onClick={() => void run()}><FlaskConical size={16}/> Run and save stress test</button>
  </div><p role="status">{message}</p>{!claims.length && <p>Save a cited claim in Scientific engine first.</p>}
    <div className="comparison-results">{runs.map(item => <article className="comparison-card" key={item.id}>
      <h2>{item.conclusion}</h2><p>{item.scope.length} selected papers · {new Date(item.created_at).toLocaleString()}</p>
      <button className="button secondary" disabled={busy} onClick={() => void open(item.id)}>Open stress evidence</button>
      <button className="button quiet" disabled={busy} onClick={() => void remove(item.id)}><Trash2 size={15}/> Delete</button>
      {item.reviews.map((event, index) => <p key={index}>{label(event.outcome)} · {event.note} · {event.evidence_ids.length} cited passages</p>)}
    </article>)}</div>
    {active && <section className="stress-result"><h2>Stress evidence for this claim</h2><p>{active.payload.interpretation}</p>
      <blockquote>{active.payload.conclusion}</blockquote><button className="text-link"
        onClick={() => inspect(active.payload.anchor.citation_id)}><BookOpen size={14}/> Inspect original claim source · p. {active.payload.anchor.page}</button>
      {Object.entries(active.payload.lanes).map(([lane, candidates]) => <section className="synthesis-dimension" key={lane}>
        <h3>{label(lane)} · {candidates.length} candidates</h3>{candidates.length ? <div className="synthesis-cells">
        {candidates.map(candidate => <article key={`${lane}-${candidate.citation_id}`}>
          <h4>{title(candidate.paper_id)} · p. {candidate.page}</h4><p>{candidate.quote}</p>
          <small>Matched terms: {candidate.matched_terms.join(', ')} · {candidate.status.replaceAll('_', ' ')}</small>
          <button className="text-link" onClick={() => inspect(candidate.citation_id)}><BookOpen size={14}/> Inspect exact source</button>
          <label><input type="checkbox" checked={evidence.includes(candidate.citation_id)}
            disabled={!evidence.includes(candidate.citation_id) && evidence.length >= 8}
            onChange={event => setEvidence(rows => event.target.checked ? [...rows, candidate.citation_id]
              : rows.filter(id => id !== candidate.citation_id))}/> Include in review</label>
        </article>)}</div> : <p>No matching passages in the selected corpus; this does not establish absence.</p>}</section>)}
      <div className="stress-review"><h3>Researcher decision</h3><select aria-label="Stress-test outcome" value={outcome}
        onChange={event => setOutcome(event.target.value)}>{outcomes.map(value =>
          <option key={value} value={value}>{label(value)}</option>)}</select>
        <label>Reasoning note<textarea value={note} maxLength={800} onChange={event => setNote(event.target.value)}/></label>
        <button className="button secondary" disabled={busy || !note.trim()} onClick={() => void review()}>Save evidence-based decision</button>
      </div></section>}</section>;
}
