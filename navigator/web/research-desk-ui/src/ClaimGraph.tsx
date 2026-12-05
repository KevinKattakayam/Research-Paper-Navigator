import { useEffect, useRef, useState } from 'react';
import { ArrowRight, BookOpen, GitBranch, Search, Trash2 } from 'lucide-react';
import ReactMarkdown from 'react-markdown';

type Paper = {id: string; title: string | null; filename: string; provenance: string};
type Candidate = {citation_id: string; paper_id: string; page: number; section: string | null; statement: string};
type Review = {decision: string; note: string; created_at: string};
type Claim = Candidate & {id: string; context: Record<string, string>; reviews: Review[]};
type Edge = {id: string; source_id: string; target_id: string; relationship: string; note: string};
type Graph = {claims: Claim[]; edges: Edge[]};
type Comparison = {relationship: string; explanation: string; required_information: string[];
  numeric: {status: string; absolute_difference?: string; unit?: string}; limitation: string;
  compatibility_state?: string; verification_status?: string;
  findings?: {facet: string; state: string}[]; left_citation_id?: string; right_citation_id?: string};
type ComparisonRun = {id: string; left_id: string; right_id: string; result: Comparison;
  reviews: {decision: string; note: string; created_at: string}[]};
type SemanticRun = {id: string; left_citation_id: string; right_citation_id: string;
  assessment: string; provider: string; model: string; citation_ids: string[];
  deterministic: Comparison; reviews: Review[]};
type Props = {
  workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>;
  inspect: (id: string) => void;
  researchAi?: {provider: 'groq' | 'gemini'; status: string};
};
const contextFields = [
  ['research_question', 'Research question'], ['dataset', 'Dataset'], ['population', 'Population'],
  ['method', 'Method'], ['protocol', 'Protocol'], ['metric', 'Metric'],
  ['metric_definition', 'Metric definition'], ['unit', 'Unit'], ['numerical_result', 'Reported value'],
  ['limitation', 'Reported limitation'], ['future_work', 'Proposed future work'],
];
const relationships = ['supports', 'contradicts', 'qualifies', 'extends', 'replicates',
  'partially_supports', 'not_comparable', 'insufficient_evidence'];
const label = (value: string) => value.replaceAll('_', ' ');

export default function ClaimGraph({ workspace, papers, api, inspect, researchAi }: Props) {
  const base = `/api/cloud/workspaces/${workspace}`;
  const graphPath = base + '/claim-graph';
  const [graph, setGraph] = useState<Graph>({claims: [], edges: []});
  const [scoped, setScoped] = useState<string[]>([]);
  const [candidates, setCandidates] = useState<Candidate[]>([]);
  const [draft, setDraft] = useState<Candidate | null>(null);
  const [challengeClaim, setChallengeClaim] = useState('');
  const [challengePapers, setChallengePapers] = useState<string[]>([]);
  const [challengeResults, setChallengeResults] = useState<Candidate[]>([]);
  const [challengeLimitation, setChallengeLimitation] = useState('');
  const [challengeOrigin, setChallengeOrigin] = useState<string | null>(null);
  const [context, setContext] = useState<Record<string, string>>({});
  const [review, setReview] = useState<string | null>(null);
  const [decision, setDecision] = useState('needs_review');
  const [note, setNote] = useState('');
  const [pair, setPair] = useState({source_id: '', target_id: ''});
  const [relation, setRelation] = useState('insufficient_evidence');
  const [linkNote, setLinkNote] = useState('');
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [comparisonRuns, setComparisonRuns] = useState<ComparisonRun[]>([]);
  const [semanticRuns, setSemanticRuns] = useState<SemanticRun[]>([]);
  const [semanticConsent, setSemanticConsent] = useState(false);
  const [semanticNotes, setSemanticNotes] = useState<Record<string, string>>({});
  const [semanticDecisions, setSemanticDecisions] = useState<Record<string, string>>({});
  const [comparisonNote, setComparisonNote] = useState<Record<string, string>>({});
  const [comparisonDecision, setComparisonDecision] = useState<Record<string, string>>({});
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const draftRef = useRef<HTMLFormElement>(null);
  const describe = (cause: unknown) => cause instanceof Error ? cause.message : 'The claim operation failed.';
  useEffect(() => {
    let active = true;
    api<Graph>(graphPath).then(data => { if (active) setGraph(data); }).catch(cause => { if (active) setError(describe(cause)); });
    api<ComparisonRun[]>(base + '/claim-comparison-runs').then(data => { if (active) setComparisonRuns(data); })
      .catch(cause => { if (active) setError(describe(cause)); });
    api<SemanticRun[]>(base + '/semantic-comparisons').then(data => { if (active) setSemanticRuns(data); })
      .catch(cause => { if (active) setError(describe(cause)); });
    return () => { active = false; };
  }, [api, graphPath]);
  const action = async (work: () => Promise<void>) => {
    setError(''); setStatus(''); setBusy(true);
    try { await work(); } catch (cause) { setError(describe(cause)); } finally { setBusy(false); }
  };
  const reload = async () => {
    const next = await api<Graph>(graphPath);
    setGraph(next);
    return next;
  };
  useEffect(() => {
    if (draft) draftRef.current?.scrollIntoView({behavior: 'smooth', block: 'center'});
  }, [draft]);
  const paperName = (id: string) => {
    const paper = papers.find(item => item.id === id);
    return paper?.title || paper?.filename || 'Research paper';
  };
  const lookupClaim = (id: string) => graph.claims.find(item => item.id === id);
  const pairReady = Boolean(pair.source_id && pair.target_id && pair.source_id !== pair.target_id);

  return <section className="analysis-page claim-workflow">
    <div className="page-intro compact"><div><h1>Scientific claims</h1>
      <p>Extract verbatim claim candidates, review their cited evidence and compare what each study reports.</p>
    </div></div>
    {error && <p className="notice warning" role="alert">{error}</p>}
    {status && <p className="notice" role="status">{status}</p>}
    <section className="claim-panel">
      <h2>Extract candidates</h2>
      {papers.filter(item => item.provenance === 'server_verified').length === 0 && <p>Upload a paper to start reviewing claims.</p>}
      <div className="claim-paper-choices">{papers.filter(item => item.provenance === 'server_verified').map(paper =>
        <label key={paper.id}><input type="checkbox" checked={scoped.includes(paper.id)}
          disabled={!scoped.includes(paper.id) && scoped.length >= 4}
          onChange={event => setScoped(rows => event.target.checked ? [...rows, paper.id] : rows.filter(id => id !== paper.id))}/>
          {paperName(paper.id)}</label>)}</div>
      <button className="button secondary" disabled={busy || !scoped.length} onClick={() => void action(async () => {
        const result = await api<{candidates: Candidate[]}>(base + '/claim-candidates', 'POST', {paper_ids: scoped});
        setCandidates(result.candidates); setDraft(null);
        setStatus(result.candidates.length ? `Found ${result.candidates.length} extractive candidates.` : 'No eligible candidates matched these papers.');
      })}><Search size={15}/> Extract from selected papers</button>
      {candidates.map((candidate, index) => <article className="claim-candidate" key={candidate.citation_id}>
        <small>{paperName(candidate.paper_id)} · page {candidate.page}{candidate.section ? ` · ${candidate.section}` : ''}</small>
        <blockquote>{candidate.statement}</blockquote>
        <div className="report-actions"><button className="text-link" onClick={() => inspect(candidate.citation_id)}><BookOpen size={14}/> Open source</button>
          <button className="button quiet" onClick={() => { setDraft(candidate); setContext({}); }}>Prepare claim {index + 1}</button></div>
      </article>)}
      {draft && <form ref={draftRef} className="numerical-form claim-draft" onSubmit={event => { event.preventDefault(); void action(async () => {
        await api(graphPath, 'POST', {citation_id: draft.citation_id, statement: draft.statement,
          context: Object.fromEntries(Object.entries(context).filter(([, value]) => value.trim()))});
        const next = await reload();
        if (challengeOrigin) {
          const target = next.claims.find(item => item.citation_id === draft.citation_id && item.statement === draft.statement);
          if (target) {
            setPair({source_id: challengeOrigin, target_id: target.id}); setRelation('contradicts'); setComparison(null);
            setStatus('Counterevidence claim saved. Review its context, then add a researcher-labeled relationship below.');
          } else setStatus('Claim saved with its exact passage. Refresh the graph to compare it.');
          setChallengeOrigin(null);
        } else setStatus('Claim saved with its exact passage.');
        setDraft(null);
      }); }}>
        <h3>Save exact claim</h3><blockquote>{draft.statement}</blockquote>
        <details><summary>Record disclosed study context</summary>
          <p>Use exact wording from the cited passage. Leave undisclosed fields empty.</p>
          <div className="claim-context-grid">{contextFields.map(([key, name]) => <label key={key}>{name}<input
            maxLength={160} value={context[key] || ''} onChange={event => setContext(values => ({ ...values, [key]: event.target.value }))}/></label>)}</div>
        </details>
        <button className="button primary" disabled={busy}>Save claim</button>
      </form>}
    </section>
    <section className="claim-panel">
      <h2>Evidence graph</h2>
      {graph.claims.length === 0 && <p>Save a candidate to create your first evidence node.</p>}
      <div className="claim-node-list">{graph.claims.map(claim => <article key={claim.id} className="claim-node">
        <small>{paperName(claim.paper_id)} · page {claim.page} · {label(claim.reviews[0]?.decision || 'needs_review')}</small>
        <blockquote>{claim.statement}</blockquote>
        <div className="report-actions">
          <button className="text-link" onClick={() => inspect(claim.citation_id)}>Inspect evidence <ArrowRight size={14}/></button>
          <button className="button quiet" onClick={() => { setReview(claim.id); setDecision('needs_review'); setNote(''); }}>Review</button>
          <button className="icon-button" aria-label="Delete claim" disabled={busy} onClick={() => void action(async () => {
            await api(graphPath + '/' + claim.id, 'DELETE'); await reload(); setComparison(null);
          })}><Trash2 size={16}/></button>
        </div>
        {claim.reviews.length > 0 && <details><summary>{claim.reviews.length} {claim.reviews.length === 1 ? 'saved review' : 'saved reviews'}</summary>
          <ul>{claim.reviews.map((item, index) => <li key={index}>{label(item.decision)} · {item.note}</li>)}</ul></details>}
        {review === claim.id && <form className="numerical-form" onSubmit={event => { event.preventDefault(); void action(async () => {
          await api(graphPath + '/' + claim.id + '/reviews', 'POST', {decision, note}); await reload(); setReview(null);
        }); }}>
          <label>Review decision<select aria-label="Review decision" value={decision} onChange={event => setDecision(event.target.value)}>
            <option value="needs_review">Needs review</option><option value="confirmed">Confirmed by reviewer</option><option value="rejected">Rejected</option>
          </select></label>
          <label>Review rationale<textarea value={note} onChange={event => setNote(event.target.value)} required maxLength={600}/></label>
          <button className="button secondary" disabled={busy}>Save review</button>
        </form>}
      </article>)}</div>
      {graph.edges.length > 0 && <ul className="claim-edge-list">{graph.edges.map(edge => <li key={edge.id}>
        <GitBranch size={16}/><div><b>{label(edge.relationship)} · researcher judgment</b><p>{edge.note}</p>
          <small>{lookupClaim(edge.source_id)?.statement} → {lookupClaim(edge.target_id)?.statement}</small></div></li>)}</ul>}
      <div className="counterevidence-panel">
        <h3>Find possible counterevidence</h3>
        <p>Search selected papers’ stored text using a saved claim. Matches are keyword results, not verified contradictions.</p>
        <div className="numerical-form">
          <label>Claim to challenge<select value={challengeClaim} aria-label="Claim to challenge" onChange={event => {
            setChallengeClaim(event.target.value); setChallengePapers([]); setChallengeResults([]); setChallengeLimitation('');
          }}><option value="">Select a saved claim</option>{graph.claims.filter(item => item.reviews[0]?.decision !== 'rejected').map(item =>
            <option key={item.id} value={item.id}>{paperName(item.paper_id)} · {item.statement.slice(0, 100)}</option>)}</select></label>
          {challengeClaim && <fieldset><legend>Search other papers in this workspace</legend>
            {papers.filter(item => item.provenance === 'server_verified' && item.id !== lookupClaim(challengeClaim)?.paper_id).map(paper =>
              <label key={paper.id}><input type="checkbox" checked={challengePapers.includes(paper.id)}
                disabled={!challengePapers.includes(paper.id) && challengePapers.length >= 4}
                onChange={event => setChallengePapers(rows => event.target.checked ? [...rows, paper.id] : rows.filter(id => id !== paper.id))}/>
                {paperName(paper.id)}</label>)}
          </fieldset>}
          <button className="button secondary" disabled={busy || !challengeClaim || !challengePapers.length} onClick={() => void action(async () => {
            const result = await api<{method: string; candidates: Candidate[]; limitation: string}>(
              base + '/claim-challenge-search', 'POST', {claim_id: challengeClaim, paper_ids: challengePapers});
            setChallengeResults(result.candidates); setChallengeLimitation(`${result.method} retrieval · ${result.limitation}`);
          })}><Search size={15}/> Search selected papers</button>
        </div>
        {challengeLimitation && <p className="note" role="status">{challengeLimitation}</p>}
        {challengeResults.map((candidate, index) => <article className="claim-candidate" key={candidate.citation_id}>
          <small>{paperName(candidate.paper_id)} · page {candidate.page}{candidate.section ? ` · ${candidate.section}` : ''}</small>
          <blockquote>{candidate.statement}</blockquote>
          <div className="report-actions"><button className="text-link" onClick={() => inspect(candidate.citation_id)}><BookOpen size={14}/> Inspect passage</button>
            <button className="button quiet" onClick={() => {
              setChallengeOrigin(challengeClaim); setDraft(candidate); setContext({});
              setStatus(`Review candidate ${index + 1} as an exact, separate claim before linking it.`);
            }}>Review as claim</button></div>
        </article>)}
        {challengeClaim && challengeResults.length === 0 && challengeLimitation && <p>No claim-like passages matched the selected papers.</p>}
      </div>
    </section>
    {graph.claims.length >= 2 && <section className="claim-panel">
      <h2>Compare claim context</h2>
      <div className="numerical-form"><div className="claim-context-grid">
        <label>First claim<select aria-label="First claim" value={pair.source_id} onChange={event => { setPair(old => ({...old, source_id: event.target.value})); setComparison(null); }}>
          <option value="">Select a claim</option>{graph.claims.map(item => <option key={item.id} value={item.id}>{item.statement}</option>)}
        </select></label>
        <label>Second claim<select aria-label="Second claim" value={pair.target_id} onChange={event => { setPair(old => ({...old, target_id: event.target.value})); setComparison(null); }}>
          <option value="">Select a claim</option>{graph.claims.map(item => <option key={item.id} value={item.id}>{item.statement}</option>)}
        </select></label>
      </div>
      <button className="button secondary" disabled={busy || !pairReady} onClick={() => void action(async () => {
        const saved = await api<{result: Comparison}>(base + '/claim-comparison-runs', 'POST', pair);
        setComparison(saved.result);
        setComparisonRuns(await api<ComparisonRun[]>(base + '/claim-comparison-runs'));
      })}>Analyze and save disclosed context</button>
      {researchAi?.status === 'available' && <div className="claim-comparison">
        <h3>Evidence-grounded semantic assessment</h3>
        <p>Compare claims from two different papers with {researchAi.provider}. This sends their exact cited passages to that provider and uses your research allowance. A generated interpretation still needs researcher review.</p>
        <label className="semantic-consent"><input type="checkbox" checked={semanticConsent} onChange={event => setSemanticConsent(event.target.checked)}/>
          I consent to send these two source passages to {researchAi.provider} for this assessment.</label>
        <button className="button secondary" disabled={busy || !pairReady || !semanticConsent ||
          lookupClaim(pair.source_id)?.paper_id === lookupClaim(pair.target_id)?.paper_id}
          onClick={() => void action(async () => {
            await api(base + '/semantic-comparisons', 'POST', {...pair, allow_external: true,
              external_provider: researchAi.provider});
            setSemanticRuns(await api<SemanticRun[]>(base + '/semantic-comparisons'));
            setSemanticConsent(false); setStatus('Two-source assessment saved for researcher review.');
          })}>Assess and save with {researchAi.provider}</button>
      </div>}
      {comparison && <div className="claim-comparison" role="status"><b>{label(comparison.relationship)}</b>
        <p>{comparison.explanation}</p>
        {comparison.required_information.length > 0 && <p>Required context: {comparison.required_information.map(label).join(', ')}.</p>}
        {comparison.numeric.status === 'compared' && <p>Reported difference: {comparison.numeric.absolute_difference} {comparison.numeric.unit}.</p>}
        {comparison.findings && <details><summary>Compared scientific facets</summary><ul>{comparison.findings.map(item =>
          <li key={item.facet}>{label(item.facet)} · {item.state}</li>)}</ul></details>}
        <small>{comparison.limitation}</small></div>}
      {comparisonRuns.length > 0 && <details><summary>{comparisonRuns.length} saved comparison runs</summary>
        {comparisonRuns.map(run => <article className="claim-comparison" key={run.id}>
          <b>{label(run.result.relationship)} · {label(run.result.compatibility_state || 'undetermined')}</b>
          <p>{run.result.explanation}</p><p>{run.result.limitation}</p>
          <div className="report-actions">
            <button className="text-link" onClick={() => inspect(run.result.left_citation_id!)}>Inspect first source</button>
            <button className="text-link" onClick={() => inspect(run.result.right_citation_id!)}>Inspect second source</button>
          </div>
          <label>Review note<input maxLength={600} value={comparisonNote[run.id] || ''}
            onChange={event => setComparisonNote(items => ({...items, [run.id]: event.target.value}))}/></label>
          <label>Review decision<select value={comparisonDecision[run.id] || 'needs_review'}
            onChange={event => setComparisonDecision(items => ({...items, [run.id]: event.target.value}))}>
            {['needs_review', 'confirmed', 'corrected', 'rejected'].map(value =>
              <option key={value} value={value}>{label(value)}</option>)}</select></label>
          <button className="button secondary" disabled={busy || !comparisonNote[run.id]?.trim()} onClick={() => void action(async () => {
            await api(base + '/claim-comparison-runs/' + run.id + '/reviews', 'POST',
              {decision: comparisonDecision[run.id] || 'needs_review', note: comparisonNote[run.id].trim()});
            setComparisonRuns(await api<ComparisonRun[]>(base + '/claim-comparison-runs'));
          })}>Save comparison review</button>
          {run.reviews.map((review, index) => <p key={index}>{label(review.decision)} · {review.note}</p>)}
        </article>)}</details>}
      {semanticRuns.length > 0 && <details><summary>{semanticRuns.length} semantic assessments</summary>
        {semanticRuns.map(run => <article className="claim-comparison" key={run.id}>
          <h3>Two-paper assessment · {run.provider} / {run.model}</h3>
          <p>Generated interpretation; source support and scientific compatibility require researcher review.</p>
          <div className="research-markdown"><ReactMarkdown>{run.assessment}</ReactMarkdown></div>
          <div className="report-actions">{run.citation_ids.map((id, index) => <button key={id}
            className="text-link" onClick={() => inspect(id)}>Inspect source {index + 1}</button>)}</div>
          <details><summary>Literal context baseline</summary><p>{run.deterministic.explanation}</p>
            <small>{run.deterministic.limitation}</small></details>
          <label>Review decision<select value={semanticDecisions[run.id] || 'needs_review'}
            onChange={event => setSemanticDecisions(items => ({...items, [run.id]: event.target.value}))}>
            <option value="needs_review">Needs review</option>
            <option value="confirmed_within_scope">Confirmed within source scope</option>
            <option value="rejected">Rejected</option></select></label>
          <label>Review rationale<textarea maxLength={600} value={semanticNotes[run.id] || ''}
            onChange={event => setSemanticNotes(items => ({...items, [run.id]: event.target.value}))}/></label>
          <button className="button secondary" disabled={busy || !semanticNotes[run.id]?.trim()}
            onClick={() => void action(async () => {
              await api(base + '/semantic-comparisons/' + run.id + '/reviews', 'POST',
                {decision: semanticDecisions[run.id] || 'needs_review', note: semanticNotes[run.id].trim()});
              setSemanticRuns(await api<SemanticRun[]>(base + '/semantic-comparisons'));
            })}>Save assessment review</button>
          {run.reviews.map((review, index) => <p key={index}>{label(review.decision)} · {review.note}</p>)}
        </article>)}</details>}
      <label>Researcher relationship<select aria-label="Researcher relationship" value={relation} onChange={event => setRelation(event.target.value)}>
        {relationships.map(item => <option key={item} value={item}>{label(item)}</option>)}</select></label>
      <label>Relationship rationale<textarea value={linkNote} onChange={event => setLinkNote(event.target.value)} maxLength={600}/></label>
      <button className="button primary" disabled={busy || !pairReady || linkNote.trim().length < 12} onClick={() => void action(async () => {
        await api(`${graphPath}/${pair.source_id}/${pair.target_id}/relationships`, 'POST', {relationship: relation, note: linkNote});
        await reload(); setLinkNote(''); setStatus('Researcher relationship saved.');
      })}>Save research relationship</button></div>
    </section>}
  </section>;
}
