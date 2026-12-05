import { useEffect, useState } from 'react';
import { BookOpen, Plus, Trash2 } from 'lucide-react';

type Claim = { id: string; paper_id: string; statement: string; context: Record<string, string> };
type Paper = { id: string; title: string | null; filename: string };
type Gap = { id: string; claim_id: string; scope: string[]; citation_id: string;
  proposal: { hypothesis: string; reported_wording: string; research_question: string;
    uncertainty: string; missing_information: string[]; search_plan: { provider: string; query: string }[] };
  source: { id: string; page: number; section: string | null; quote: string };
  reviews: { decision: string; note: string; created_at: string }[] };
type ChallengeRun = { id: string; gap_id: string; query: string; status: string; created_at: string;
  candidates: { id: string; citation_id: string; matched_terms: string[]; screening_hint: string;
    source: { id: string; page: number; quote: string; section: string | null };
    screenings: { verdict: string; note: string; created_at: string }[] }[] };
type Dependencies = { version: string; nodes: { id: string; kind: string; citation_id?: string; status?: string }[];
  edges: { child: string; parent: string; role: string }[]; truncated: boolean; limitation: string };
type Props = { workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>;
  inspect: (id: string) => void };

export default function ResearchGaps({ workspace, papers, api, inspect }: Props) {
  const base = `/api/cloud/workspaces/${workspace}`;
  const [claims, setClaims] = useState<Claim[]>([]);
  const [gaps, setGaps] = useState<Gap[]>([]);
  const [runs, setRuns] = useState<ChallengeRun[]>([]);
  const [dependencies, setDependencies] = useState<Dependencies | null>(null);
  const [claimId, setClaimId] = useState('');
  const [scope, setScope] = useState<string[]>([]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [screenNotes, setScreenNotes] = useState<Record<string, string>>({});
  const [verdicts, setVerdicts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const refresh = async () => {
    const [graph, saved, challenges, lineage] = await Promise.all([
      api<{ claims: Claim[] }>(`${base}/claim-graph`), api<Gap[]>(`${base}/research-gaps`),
      api<ChallengeRun[]>(`${base}/research-gap-challenges`),
      api<Dependencies>(`${base}/research-gap-dependencies`),
    ]);
    setClaims(graph.claims.filter((claim) => Boolean(claim.context.limitation || claim.context.future_work)));
    setGaps(saved);
    setRuns(challenges);
    setDependencies(lineage);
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
  const challenge = async (gap: Gap) => {
    setBusy(true); setMessage('');
    try {
      const result = await api<{ candidate_count: number }>(`${base}/research-gaps/${gap.id}/challenges`, 'POST', {});
      await refresh(); setMessage(`Saved private-paper challenge run with ${result.candidate_count} passage candidates.`);
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const screen = async (candidateId: string) => {
    const note = screenNotes[candidateId]?.trim(); if (!note) return;
    setBusy(true); setMessage('');
    try {
      await api(`${base}/research-gap-challenges/${candidateId}/screenings`, 'POST',
        { verdict: verdicts[candidateId] || 'requires_full_text_review', note });
      await refresh(); setMessage('Screening verdict saved with the exact passage.');
    } catch (error) { setMessage(String(error)); } finally { setBusy(false); }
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
    <button className="button secondary" disabled={busy || gap.scope.length < 2}
      onClick={() => void challenge(gap)}>Search selected private papers for possible counterevidence</button>
    {gap.scope.length < 2 && <p>Select another paper when saving a gap to run a private-corpus challenge.</p>}
    {runs.filter((run) => run.gap_id === gap.id).map((run) => <section className="gap-run" key={run.id}>
      <h3>Private-paper challenge · {new Date(run.created_at).toLocaleString()}</h3>
      <p>{run.candidates.length} exact passage candidates. Matches are not verified counterexamples.</p>
      {!run.candidates.length && <p>No matching evidence was found in the selected papers; this does not establish global novelty.</p>}
      {run.candidates.map((candidate) => <div className="gap-candidate" key={candidate.id}>
        <p><strong>{candidate.screenings[0]?.verdict.replaceAll('_', ' ') || 'Requires full-text review'}</strong>
          {' · '}matched terms: {candidate.matched_terms.join(', ')}</p>
        <blockquote>{candidate.source.quote}</blockquote>
        <button className="button quiet" onClick={() => inspect(candidate.citation_id)}>
          <BookOpen size={15}/> Inspect cited passage · p. {candidate.source.page}</button>
        <label className="gap-review">Screening note<input value={screenNotes[candidate.id] || ''} maxLength={600}
          onChange={(event) => setScreenNotes((items) => ({ ...items, [candidate.id]: event.target.value }))}/></label>
        <select aria-label="Screening verdict" className="gap-select" value={verdicts[candidate.id] || 'requires_full_text_review'}
          onChange={(event) => setVerdicts((items) => ({ ...items, [candidate.id]: event.target.value }))}>
          {['requires_full_text_review', 'direct_counterexample', 'partial_counterexample',
            'related_but_different', 'insufficient_information', 'not_relevant'].map((value) =>
            <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select>
        <button className="button secondary" disabled={busy || !screenNotes[candidate.id]?.trim()}
          onClick={() => void screen(candidate.id)}>Save screening</button>
        {candidate.screenings.length > 0 && <details><summary>{candidate.screenings.length} review events</summary><ul>
          {candidate.screenings.map((review, index) => <li key={`${review.created_at}-${index}`}>
            {review.verdict.replaceAll('_', ' ')} · {review.note}</li>)}</ul></details>}
      </div>)}
    </section>)}
    {dependencies && <details className="gap-lineage"><summary>Evidence dependencies</summary>
      <p>{dependencies.limitation}{dependencies.truncated ? ' The dependency view reached its display limit.' : ''}</p>
      <ul>{dependencies.edges.filter((edge) => edge.child === `gap:${gap.id}` ||
        runs.some((run) => run.gap_id === gap.id && edge.parent === `challenge_run:${run.id}`)).map((edge, index) => {
          const parent = dependencies.nodes.find((node) => node.id === edge.parent);
          return <li key={`${edge.child}-${edge.parent}-${index}`}>{edge.role.replaceAll('_', ' ')} · {parent?.kind || 'source'}
            {parent?.citation_id && <button className="text-link" onClick={() => inspect(parent.citation_id!)}>Inspect source</button>}</li>;
        })}</ul></details>}
    <label className="gap-review">Review note<input value={notes[gap.id] || ''} maxLength={600}
      onChange={(event) => setNotes((items) => ({...items, [gap.id]: event.target.value}))}/></label>
    <div className="paper-card-actions gap-actions">{(['needs_review', 'narrow_scope', 'approve_within_scope', 'reject'] as const).map((decision) =>
      <button className="button secondary" key={decision} disabled={busy || !notes[gap.id]?.trim()}
        onClick={() => void review(gap, decision)}>{decision.replaceAll('_', ' ')}</button>)}
      <button className="button quiet" disabled={busy} onClick={() => void remove(gap)}><Trash2 size={15}/> Delete gap</button></div>
  </article>)}</div></section>;
}
