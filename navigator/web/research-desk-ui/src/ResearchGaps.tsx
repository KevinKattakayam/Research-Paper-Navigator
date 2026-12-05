import { useEffect, useState } from 'react';
import { BookOpen, Plus, Trash2 } from 'lucide-react';

type Claim = { id: string; paper_id: string; statement: string; context: Record<string, string> };
type Paper = { id: string; title: string | null; filename: string };
type Gap = { id: string; claim_id: string; scope: string[]; citation_id: string;
  proposal: { hypothesis: string; reported_wording: string; research_question: string;
    uncertainty: string; missing_information: string[]; search_plan: { provider: string; query: string }[] };
  source: { id: string; page: number; section: string | null; quote: string };
  reviews: { decision: string; note: string; created_at: string }[] };
type Props = { workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>;
  inspect: (id: string) => void };

export default function ResearchGaps({ workspace, papers, api, inspect }: Props) {
  const base = `/api/cloud/workspaces/${workspace}`;
  const [claims, setClaims] = useState<Claim[]>([]);
  const [gaps, setGaps] = useState<Gap[]>([]);
  const [claimId, setClaimId] = useState('');
  const [scope, setScope] = useState<string[]>([]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const refresh = async () => {
    const [graph, saved] = await Promise.all([
      api<{ claims: Claim[] }>(`${base}/claim-graph`), api<Gap[]>(`${base}/research-gaps`),
    ]);
    setClaims(graph.claims.filter((claim) => Boolean(claim.context.limitation || claim.context.future_work)));
    setGaps(saved);
  };
  useEffect(() => { void refresh().catch((error) => setMessage(String(error))); }, [workspace]);
  const selected = claims.find((claim) => claim.id === claimId);
  const save = async () => {
    if (!selected) return;
    setBusy(true); setMessage('');
    try {
      await api(`${base}/research-gaps`, 'POST', { claim_id: selected.id,
        paper_ids: [...new Set([selected.paper_id, ...scope])].slice(0, 4) });
      await refresh(); setMessage('Gap hypothesis saved with its source citation.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const review = async (gap: Gap, decision: string) => {
    const note = notes[gap.id]?.trim(); if (!note) return;
    setBusy(true); setMessage('');
    try {
      await api(`${base}/research-gaps/${gap.id}/reviews`, 'POST', { decision, note });
      await refresh(); setMessage('Review saved.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const remove = async (gap: Gap) => {
    if (!window.confirm('Delete this research-gap hypothesis and its reviews?')) return;
    setBusy(true); setMessage('');
    try { await api(`${base}/research-gaps/${gap.id}`, 'DELETE'); await refresh(); setMessage('Gap removed.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  return <section className="analysis-page"><div className="page-intro compact"><div>
    <p className="eyebrow">SOURCE-BOUNDED HYPOTHESES</p><h1>Research gaps</h1>
    <p>Develop a question from an exact reported limitation or future-work statement. A gap here is a hypothesis within the selected papers, not a claim of global novelty.</p>
  </div></div><div className="selection-table gap-form"><div className="table-heading">Select a saved claim with exact limitation or future-work context</div>
    <select className="gap-select" aria-label="Source claim" value={claimId} onChange={(event) => setClaimId(event.target.value)}><option value="">Choose a claim</option>
      {claims.map((claim) => <option key={claim.id} value={claim.id}>{claim.statement.slice(0, 120)}</option>)}</select>
    <div className="table-heading">Additional papers in this hypothesis scope</div>
    {papers.filter((paper) => paper.id !== selected?.paper_id).map((paper) => <label className="selection-row" key={paper.id}>
      <input type="checkbox" checked={scope.includes(paper.id)} onChange={(event) => setScope((rows) => event.target.checked ? [...rows, paper.id].slice(0, 3) : rows.filter((id) => id !== paper.id))}/>
      {paper.title || paper.filename}</label>)}
    <button className="button primary" disabled={!selected || busy} onClick={() => void save()}><Plus size={16}/> Save gap hypothesis</button>
  </div><p role="status">{message}</p>{!claims.length && <p>Save a cited claim with limitation or future-work context in the claim graph first.</p>}
  <div className="comparison-results gap-results">{gaps.map((gap) => <article className="comparison-card gap-card" key={gap.id}>
    <p className="eyebrow">{gap.reviews[0]?.decision.replaceAll('_', ' ') || 'Needs review'} · {gap.scope.length} selected papers</p>
    <h2>{gap.proposal.hypothesis}</h2><p><strong>Research question:</strong> {gap.proposal.research_question}</p>
    <blockquote>{gap.source.quote}</blockquote><button className="button secondary" onClick={() => inspect(gap.citation_id)}>
      <BookOpen size={15}/> Inspect exact source · p. {gap.source.page}</button>
    <p>{gap.proposal.uncertainty}</p>{gap.proposal.missing_information.length > 0 &&
      <p>Missing context: {gap.proposal.missing_information.join(', ')}</p>}
    <details><summary>Bounded literature challenge plan</summary><ul>{gap.proposal.search_plan.map((step) =>
      <li key={step.provider}>{step.provider}: {step.query}</li>)}</ul><p>These searches are proposed; they have not been run.</p></details>
    <label className="gap-review">Review note<input value={notes[gap.id] || ''} maxLength={600}
      onChange={(event) => setNotes((items) => ({...items, [gap.id]: event.target.value}))}/></label>
    <div className="paper-card-actions gap-actions">{(['needs_review', 'narrow_scope', 'approve_within_scope', 'reject'] as const).map((decision) =>
      <button className="button secondary" key={decision} disabled={busy || !notes[gap.id]?.trim()}
        onClick={() => void review(gap, decision)}>{decision.replaceAll('_', ' ')}</button>)}
      <button className="button quiet" disabled={busy} onClick={() => void remove(gap)}><Trash2 size={15}/> Delete gap</button></div>
  </article>)}</div></section>;
}
