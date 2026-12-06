import { useEffect, useState } from 'react';
import { BookOpen, ClipboardCheck, FileText, Trash2 } from 'lucide-react';

type Paper = {id: string; title: string | null; filename: string; provenance: string};
type Source = {id: string; paper_id: string; page: number; section: string | null; quote: string};
type Protocol = {title: string; objectives: string; questions: string[]; inclusion: string[]; exclusion: string[];
  search_terms: string[]; strategy: string; extraction_fields: string[]; providers: string[]; final_stage: string};
type ReviewPaper = Paper & {suspected_duplicate_of: string | null};
type Screening = {paper_id: string; stage: string; decision: string; reason: string;
  citation_id: string | null; duplicate_of: string | null; created_at: string};
type Extraction = {paper_id: string; field: string; state: string; citation_id: string | null;
  quote: string | null; quality: string; quality_note: string};
type Synthesis = {id: string; snapshot: {question: string[]; progress: Record<string, number>;
  included_papers: ReviewPaper[]; reported_extractions: Extraction[]; unavailable_extractions: Extraction[];
  citation_ids: string[]; limitations: string[]}};
type Review = {id: string; revision: number; protocol: Protocol; papers: ReviewPaper[];
  screenings: Screening[]; extractions: Extraction[]; syntheses: Synthesis[]; progress: Record<string, number>};
type Summary = {id: string; title: string; revision: number; paper_count: number};
type Props = {workspace: string; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>; inspect: (id: string) => void};
const lines = (value: string) => value.split('\n').map(item => item.trim()).filter(Boolean);
const label = (value: string) => value.replaceAll('_', ' ');

export default function LiteratureReviews({workspace, papers, api, inspect}: Props) {
  const base = `/api/cloud/workspaces/${workspace}/literature-reviews`;
  const [history, setHistory] = useState<Summary[]>([]);
  const [active, setActive] = useState<Review | null>(null);
  const [scope, setScope] = useState<string[]>([]);
  const [draft, setDraft] = useState({title: '', objectives: '', questions: '', inclusion: '', exclusion: '',
    search_terms: '', strategy: '', extraction_fields: 'Methodology\nDataset\nNumerical outcomes'});
  const [sources, setSources] = useState<Record<string, Source[]>>({});
  const [screening, setScreening] = useState<Record<string, {stage: string; decision: string; reason: string;
    citation_id: string; duplicate_of: string}>>({});
  const [extraction, setExtraction] = useState<Record<string, {field: string; state: string; citation_id: string;
    quote: string; quality: string; quality_note: string}>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const paperName = (id: string) => papers.find(item => item.id === id)?.title ||
    papers.find(item => item.id === id)?.filename || 'Research paper';
  const refresh = async () => setHistory(await api<Summary[]>(base));
  useEffect(() => { void refresh().catch(error => setMessage(String(error))); }, [workspace]);
  const open = async (id: string) => {
    setBusy(true); setMessage('');
    try { const item = await api<Review>(`${base}/${id}`); setActive(item); setSources({});
      setDraft({title: item.protocol.title, objectives: item.protocol.objectives,
        questions: item.protocol.questions.join('\n'), inclusion: item.protocol.inclusion.join('\n'),
        exclusion: item.protocol.exclusion.join('\n'), search_terms: item.protocol.search_terms.join('\n'),
        strategy: item.protocol.strategy, extraction_fields: item.protocol.extraction_fields.join('\n')});
      await refresh(); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const protocol = (): Protocol => ({title: draft.title.trim(), objectives: draft.objectives.trim(),
    questions: lines(draft.questions), inclusion: lines(draft.inclusion), exclusion: lines(draft.exclusion),
    search_terms: lines(draft.search_terms), strategy: draft.strategy.trim(),
    extraction_fields: lines(draft.extraction_fields), providers: ['crossref', 'arxiv'], final_stage: 'full_text'});
  const create = async () => {
    setBusy(true); setMessage('');
    try { const item = await api<{id: string}>(base, 'POST', {paper_ids: scope, protocol: protocol()});
      await open(item.id); setMessage('Review protocol saved. Screening decisions remain researcher judgments.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const revise = async () => {
    if (!active) return; setBusy(true); setMessage('');
    try { await api(`${base}/${active.id}/revisions`, 'POST',
        {expected_revision: active.revision, protocol: protocol()});
      await open(active.id); setMessage('Protocol revision saved; earlier syntheses were invalidated.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const loadSources = async (paper: string) => {
    if (!active) return;
    setBusy(true); setMessage('');
    try { const found = await api<Source[]>(`${base}/${active.id}/papers/${paper}/sources`);
      setSources(old => ({...old, [paper]: found})); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const screen = async (paper: string) => {
    if (!active) return; const form = screening[paper] || {stage: 'title', decision: 'unresolved', reason: '', citation_id: '', duplicate_of: ''};
    setBusy(true); setMessage('');
    try { await api(`${base}/${active.id}/screenings`, 'POST', {paper_id: paper,
        stage: form.stage, decision: form.decision, reason: form.reason.trim(),
        citation_id: form.citation_id || null, duplicate_of: form.duplicate_of || null});
      await open(active.id); setMessage('Screening decision saved with its stated source basis.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const extract = async (paper: string) => {
    if (!active) return; const form = extraction[paper]; if (!form) return;
    setBusy(true); setMessage('');
    try { await api(`${base}/${active.id}/extractions`, 'POST', {paper_id: paper,
        field: form.field, state: form.state, citation_id: form.state === 'reported' ? form.citation_id : null,
        quote: form.state === 'reported' ? form.quote.trim() : null,
        quality: form.quality, quality_note: form.quality_note.trim()});
      await open(active.id); setMessage('Exact evidence extraction and quality judgment saved.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const synthesize = async () => {
    if (!active) return; setBusy(true); setMessage('');
    try { await api(`${base}/${active.id}/syntheses`, 'POST', {}); await open(active.id);
      setMessage('Citation-backed selected-paper synthesis saved. No pooled effect was calculated.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!active || !window.confirm('Delete this review, protocol, screenings and extractions?')) return;
    setBusy(true); setMessage('');
    try { await api(`${base}/${active.id}`, 'DELETE'); setActive(null); await refresh();
      setMessage('Literature review deleted.'); }
    catch (error) { setMessage(String(error)); } finally { setBusy(false); }
  };
  const updateScreen = (paper: string, patch: Partial<NonNullable<typeof screening[string]>>) =>
    setScreening(old => ({...old, [paper]: {...(old[paper] || {stage: 'title', decision: 'unresolved', reason: '',
      citation_id: '', duplicate_of: ''}), ...patch}}));
  const updateExtraction = (paper: string, patch: Partial<NonNullable<typeof extraction[string]>>) =>
    setExtraction(old => ({...old, [paper]: {...(old[paper] || {field: active?.protocol.extraction_fields[0] || '',
      state: 'reported', citation_id: '', quote: '', quality: 'unclear', quality_note: ''}), ...patch}}));
  return <section className="analysis-page literature-reviews"><div className="page-intro compact"><div>
    <p className="eyebrow">TRANSPARENT STUDY SELECTION</p><h1>Systematic literature reviews</h1>
    <p>Record a protocol, screen selected private papers, extract exact evidence and track every decision. This workspace review does not claim an exhaustive literature search.</p>
  </div></div>{message && <p className="notice" role="status">{message}</p>}
    <section className="claim-panel"><h2>{active ? 'Revise protocol' : 'Create review protocol'}</h2>
      <p>Use Literature discovery to identify additional papers, then upload authorized full text to include it here. Search terms and providers are recorded in the protocol.</p>
      <div className="review-form"><label>Review title<input value={draft.title} maxLength={160}
        onChange={event => setDraft(old => ({...old, title: event.target.value}))}/></label>
        <label>Objectives<textarea value={draft.objectives} maxLength={1200}
          onChange={event => setDraft(old => ({...old, objectives: event.target.value}))}/></label>
        {([['questions','Research questions'], ['inclusion','Inclusion criteria'],
          ['exclusion','Exclusion criteria'], ['search_terms','Search terms'],
          ['extraction_fields','Evidence extraction fields']] as const).map(([key, name]) => <label key={key}>{name} · one per line
          <textarea value={draft[key]} onChange={event => setDraft(old => ({...old, [key]: event.target.value}))}/></label>)}
        <label>Search strategy and limitations<textarea value={draft.strategy} maxLength={1200}
          onChange={event => setDraft(old => ({...old, strategy: event.target.value}))}/></label>
      </div>
      {!active && <fieldset><legend>Verified workspace papers</legend>{papers.filter(item => item.provenance === 'server_verified')
        .map(item => <label className="selection-row" key={item.id}><input type="checkbox"
          checked={scope.includes(item.id)} disabled={!scope.includes(item.id) && scope.length >= 20}
          onChange={event => setScope(old => event.target.checked ? [...old, item.id] : old.filter(id => id !== item.id))}/>
          {paperName(item.id)}</label>)}</fieldset>}
      <button className="button primary" disabled={busy || !draft.title.trim() || !draft.objectives.trim() ||
        !lines(draft.questions).length || !lines(draft.inclusion).length || !lines(draft.exclusion).length ||
        !lines(draft.extraction_fields).length || (!active && !scope.length)} onClick={() => void (active ? revise() : create())}>
        <ClipboardCheck size={16}/>{active ? 'Save protocol revision' : 'Create review'}</button>
    </section>
    <section className="claim-panel"><h2>Saved reviews</h2>{!history.length && <p>No literature reviews saved yet.</p>}
      {history.map(item => <article className="comparison-card" key={item.id}><h3>{item.title}</h3>
        <p>{item.paper_count} selected papers · protocol revision {item.revision}</p>
        <button className="button secondary" onClick={() => void open(item.id)}>Open review</button></article>)}
    </section>
    {active && <section className="claim-panel"><div className="report-actions"><h2>{active.protocol.title}</h2>
      <button className="icon-button" aria-label="Delete literature review" onClick={() => void remove()}><Trash2 size={16}/></button></div>
      <p>Revision {active.revision} · {active.protocol.objectives}</p>
      <p>Questions: {active.protocol.questions.join(' · ')}</p>
      <p>Inclusion: {active.protocol.inclusion.join(' · ')} · Exclusion: {active.protocol.exclusion.join(' · ')}</p>
      <p>Progress: {Object.entries(active.progress).map(([key, value]) => `${label(key)} ${value}`).join(' · ')}</p>
      {active.papers.map(paper => { const form = screening[paper.id] || {stage: 'title', decision: 'unresolved', reason: '',
        citation_id: '', duplicate_of: ''}; const latest = active.screenings.find(item => item.paper_id === paper.id);
        const extractForm = extraction[paper.id] || {field: active.protocol.extraction_fields[0], state: 'reported',
          citation_id: '', quote: '', quality: 'unclear', quality_note: ''};
        return <article className="comparison-card" key={paper.id}><h3>{paper.title || paper.filename}</h3>
          {paper.suspected_duplicate_of && <p className="notice warning">Possible DOI duplicate of {paperName(paper.suspected_duplicate_of)}. Verify before excluding.</p>}
          <p>Latest screening: {latest ? `${label(latest.decision)} at ${label(latest.stage)} · ${latest.reason}` : 'Awaiting screening'}</p>
          <button className="button quiet" onClick={() => void loadSources(paper.id)}>Load exact passages</button>
          <div className="review-form"><label>Stage<select value={form.stage} onChange={event => updateScreen(paper.id,{stage:event.target.value})}>
            {['title','abstract','full_text'].map(value => <option key={value} value={value}>{label(value)}</option>)}</select></label>
            <label>Decision<select value={form.decision} onChange={event => updateScreen(paper.id,{decision:event.target.value})}>
              {['unresolved','requires_full_text','included','excluded','duplicate'].map(value =>
                <option key={value} value={value}>{label(value)}</option>)}</select></label>
            <label>Reason<textarea value={form.reason} maxLength={1200} onChange={event => updateScreen(paper.id,{reason:event.target.value})}/></label>
            {form.decision === 'duplicate' && <label>Duplicate of<select value={form.duplicate_of}
              onChange={event => updateScreen(paper.id,{duplicate_of:event.target.value})}><option value="">Select paper</option>
              {active.papers.filter(item => item.id !== paper.id).map(item => <option key={item.id} value={item.id}>
                {item.title || item.filename}</option>)}</select></label>}
            <label>Exact screening passage<select value={form.citation_id} onChange={event => updateScreen(paper.id,{citation_id:event.target.value})}>
              <option value="">None for title/abstract stage</option>{(sources[paper.id] || []).map(item =>
                <option key={item.id} value={item.id}>p. {item.page} · {item.quote.slice(0, 110)}</option>)}</select></label>
          </div><button className="button secondary" disabled={busy || !form.reason.trim() ||
            form.stage === 'full_text' && form.decision === 'included' && !form.citation_id} onClick={() => void screen(paper.id)}>
            Save screening decision</button>
          {latest?.citation_id && <button className="text-link" onClick={() => inspect(latest.citation_id!)}><BookOpen size={14}/> Inspect screening evidence</button>}
          <details><summary>Evidence extraction and quality</summary><div className="review-form">
            <label>Protocol field<select value={extractForm.field} onChange={event => updateExtraction(paper.id,{field:event.target.value})}>
              {active.protocol.extraction_fields.map(field => <option key={field} value={field}>{field}</option>)}</select></label>
            <label>Reporting state<select value={extractForm.state} onChange={event => updateExtraction(paper.id,{state:event.target.value})}>
              <option value="reported">Reported</option><option value="unavailable">Unavailable in reviewed text</option></select></label>
            {extractForm.state === 'reported' && <><label>Exact source passage<select value={extractForm.citation_id}
              onChange={event => { const source = (sources[paper.id] || []).find(item => item.id === event.target.value);
                updateExtraction(paper.id,{citation_id:event.target.value,quote:source?.quote || ''}); }}>
              <option value="">Select a loaded passage</option>{(sources[paper.id] || []).map(item =>
                <option key={item.id} value={item.id}>p. {item.page} · {item.quote.slice(0, 110)}</option>)}</select></label>
              <label>Exact quoted wording<textarea value={extractForm.quote} maxLength={1200}
                onChange={event => updateExtraction(paper.id,{quote:event.target.value})}/></label></>}
            <label>Quality judgment<select value={extractForm.quality}
              onChange={event => updateExtraction(paper.id,{quality:event.target.value})}>
              {['unclear','low','moderate','high'].map(value => <option key={value} value={value}>{value}</option>)}</select></label>
            <label>Quality rationale<textarea value={extractForm.quality_note} maxLength={600}
              onChange={event => updateExtraction(paper.id,{quality_note:event.target.value})}/></label>
          </div><button className="button secondary" disabled={busy || extractForm.state === 'reported' &&
            (!extractForm.citation_id || !extractForm.quote.trim())} onClick={() => void extract(paper.id)}>
            Save extraction</button></details>
        </article>; })}
      <button className="button primary" disabled={busy} onClick={() => void synthesize()}><FileText size={16}/> Save review synthesis</button>
      {active.syntheses.map(item => <article className="comparison-card" key={item.id}>
        <h3>Cited selected-paper synthesis</h3><p>{item.snapshot.included_papers.length} included studies · {item.snapshot.reported_extractions.length} reported extractions</p>
        {item.snapshot.reported_extractions.map((entry,index) => <p key={index}>{entry.field}: {entry.quote}
          {entry.citation_id && <button className="text-link" onClick={() => inspect(entry.citation_id!)}>
            <BookOpen size={14}/> Inspect exact citation</button>}</p>)}
        <ul>{item.snapshot.limitations.map((text,index) => <li key={index}>{text}</li>)}</ul></article>)}
    </section>}
  </section>;
}
