import { useEffect, useState } from 'react';
import { FileText, Search, Trash2 } from 'lucide-react';

type Source = { id: string; paper_id: string; page: number; quote: string };
type Paper = { id: string; title: string | null; filename: string };
type Operand = { source_id: string; original: string; unit: string };
type Operation = 'absolute_difference' | 'signed_difference' | 'relative_change' | 'percentage_points' | 'ratio' | 'sample_size_difference' | 'convert';
type Record = { id: string; operation: Operation; formula: string; result: { value: string; unit: string };
  operands: (Operand & { source: { id: string; page: number } })[]; limitations: string[] };
type Props = {
  workspace: string; sources: Source[]; papers: Paper[];
  api: <T>(path: string, method?: string, body?: unknown) => Promise<T>;
  inspect: (id: string) => void;
};
const operations: { value: Operation; label: string }[] = [
  { value: 'signed_difference', label: 'Signed difference' }, { value: 'absolute_difference', label: 'Absolute difference' },
  { value: 'relative_change', label: 'Relative change (%)' }, { value: 'percentage_points', label: 'Percentage-point difference' },
  { value: 'ratio', label: 'Ratio' }, { value: 'sample_size_difference', label: 'Sample-size difference' },
  { value: 'convert', label: 'Unit conversion' },
];
const units = ['number', 'count', '%', 'fraction', 's', 'ms', 'min', 'g', 'mg', 'kg', 'm', 'cm', 'mm'];
const empty = (): Operand => ({source_id: '', original: '', unit: 'number'});

export default function NumericalVerification({workspace, sources, papers, api, inspect}: Props) {
  const [matches, setMatches] = useState(sources);
  const [query, setQuery] = useState('');
  const [operation, setOperation] = useState<Operation>('signed_difference');
  const [operands, setOperands] = useState<Operand[]>([empty(), empty()]);
  const [context, setContext] = useState('');
  const [target, setTarget] = useState('ms');
  const [history, setHistory] = useState<Record[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const base = `/api/cloud/workspaces/${workspace}`;
  const path = base + '/numerical-records';
  const single = operation === 'convert';
  const report = (cause: unknown) => setError(cause instanceof Error ? cause.message : 'Numerical verification failed.');
  useEffect(() => {
    let active = true;
    api<Record[]>(path).then(result => { if (active) setHistory(result); }).catch(cause => { if (active) report(cause); });
    return () => { active = false; };
  }, [api, path]);
  const action = async (work: () => Promise<void>) => {
    setBusy(true); setError('');
    try { await work(); } catch (cause) { report(cause); } finally { setBusy(false); }
  };
  const changeOperand = (index: number, update: Partial<Operand>) =>
    setOperands(old => old.map((operand, slot) => slot === index ? { ...operand, ...update } : operand));
  const verify = () => action(async () => {
    const result = await api<Record>(path, 'POST', {
      operation, operands: operands.slice(0, single ? 1 : 2), context_note: context,
      target_unit: single ? target : null,
    });
    setHistory(await api<Record[]>(path));
    if (!result.id) throw new Error('The calculation could not be saved.');
  });
  return <section className="analysis-page numerical-workflow">
    <div className="page-intro compact"><div><h1>Numerical verification</h1>
      <p>Recompute reported point values from exact PDF passages. Specify units and the context that makes a comparison valid.</p>
    </div></div>
    {error && <div className="notice warning" role="alert">{error}</div>}
    <form className="numerical-search" onSubmit={event => {
      event.preventDefault();
      void action(async () => setMatches(await api<Source[]>(base + '/evidence-search', 'POST', { query: query.trim() })));
    }}><label className="input-search"><Search size={16}/><input aria-label="Search source passages" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search for a metric, baseline or measurement" maxLength={300}/></label>
      <button className="button secondary" disabled={busy || !query.trim()}>Find passages</button>
    </form>
    <form className="numerical-form" onSubmit={event => { event.preventDefault(); void verify(); }}>
      <label>Calculation<select aria-label="Calculation" value={operation} onChange={event => setOperation(event.target.value as Operation)}>
        {operations.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
      <div className="number-source-grid">{operands.slice(0, single ? 1 : 2).map((operand, index) =>
        <fieldset key={index}><legend>{single ? 'Reported value' : index === 0 ? 'Baseline' : 'Candidate'}</legend>
          <label>Passage<select aria-label="Passage" required value={operand.source_id} onChange={event => changeOperand(index, {source_id: event.target.value})}>
            <option value="">Select a stored passage</option>
            {matches.map(source => <option key={source.id} value={source.id}>{papers.find(p => p.id === source.paper_id)?.title || 'Paper'}, p. {source.page} · {source.quote.slice(0, 104)}</option>)}
          </select></label>
          {operand.source_id && <button className="text-link" type="button" onClick={() => inspect(operand.source_id)}>Inspect exact passage</button>}
          <label>Exact written number<input required value={operand.original} onChange={event => changeOperand(index, {original: event.target.value})} maxLength={48} placeholder="e.g. 23 or 12.5%"/></label>
          <label>Unit<select aria-label="Unit" value={operand.unit} onChange={event => changeOperand(index, {unit: event.target.value})}>{units.map(unit => <option key={unit}>{unit}</option>)}</select></label>
        </fieldset>
      )}</div>
      {single ? <label>Convert to<select aria-label="Convert to" value={target} onChange={event => setTarget(event.target.value)}>{units.map(unit => <option key={unit}>{unit}</option>)}</select></label>
        : <label>Why are these values comparable?<textarea required value={context} onChange={event => setContext(event.target.value)} maxLength={400} placeholder="Identify a shared metric, dataset and evaluation setup." /></label>}
      <button className="button primary" disabled={busy}>Verify and save</button>
    </form>
    <section className="numerical-history"><h2>Saved calculations</h2>
      {history.length === 0 ? <p>No saved calculations in this workspace.</p> : history.map(record =>
        <article className="report-row" key={record.id}><div className="report-icon"><FileText size={18}/></div><div>
          <h3>{operations.find(item => item.value === record.operation)?.label} · {record.result.value} {record.result.unit}</h3>
          <p>{record.formula}</p><p>{record.limitations[0]}</p>
          <div className="report-actions">{record.operands.map((item, index) => <button className="text-link" key={index} onClick={() => inspect(item.source.id)}>{item.original} · page {item.source.page}</button>)}</div>
        </div><button className="icon-button" aria-label="Delete calculation" disabled={busy} onClick={() => void action(async () => {
          await api(path + '/' + record.id, 'DELETE'); setHistory(records => records.filter(item => item.id !== record.id));
        })}><Trash2 size={16}/></button></article>
      )}
    </section>
  </section>;
}
