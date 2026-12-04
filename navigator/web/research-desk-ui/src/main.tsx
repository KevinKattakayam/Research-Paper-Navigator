import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, ArrowDownToLine, ArrowRight, BookOpen, Check, ChevronDown, ChevronLeft,
  ChevronRight, CircleHelp, Command, FilePlus2, FileText, Filter, FlaskConical,
  GraduationCap, Grid2X2, History, House, Library, LoaderCircle, LogOut, Menu, MessageSquareText,
  Moon, MoreHorizontal, PanelLeftClose, PanelLeftOpen, PanelRightClose, Plus, Search, Send,
  Settings2, ShieldCheck, Sparkles, Sun, Table2, Trash2, Upload, X, ZoomIn, ZoomOut,
} from 'lucide-react';
import './style.css';

type Workspace = { id: string; title: string; theme: 'system' | 'light' | 'dark' };
type Paper = { id: string; document_id: string | null; filename: string; title: string | null; authors: string | null; doi: string | null; page_count: number; provenance: string; created_at: string };
type Citation = { id: string; paper_id: string; document_id: string | null; page: number; section: string | null; quote: string; provenance: string };
type Turn = { id?: string; thread_id: string; question: string; answer: string; citation_ids: string[]; created_at: string };
type Job = { document: string; state: string; attempts?: number };
type Capabilities = { discovery: boolean; lexical: boolean; ingestion: boolean; pdf_upload: null | { max_bytes: number; max_pages: number; approved_files_only: boolean }; citation_preview: boolean; gemini: boolean; pdf_reader: boolean; research_desk: boolean; saved_reports: boolean; research_conversations: boolean; paper_library: boolean; account_entry: boolean };
type Report = { id: string; title: string; query: string; source_count: number; created_at: string };
type UploadTask = { id: string; name: string; size: number; progress: number; file?: File; status: 'queued' | 'uploading' | 'processing' | 'ready' | 'failed'; documentId?: string; error?: string };
type PageKey = 'overview' | 'library' | 'assistant' | 'discovery' | 'reproducibility' | 'numbers' | 'reports' | 'history' | 'engine' | 'settings';

const Icon = ({ children, size = 18 }: { children: React.ReactNode; size?: number }) => <span className="icon" aria-hidden="true">{React.cloneElement(children as React.ReactElement<{size?: number}>, { size })}</span>;
const NAV: { group: string; items: { key: PageKey; label: string; icon: React.ReactNode; capability?: keyof Capabilities }[] }[] = [
  { group: 'Workspace', items: [{ key: 'overview', label: 'Overview', icon: <House /> }, { key: 'library', label: 'Paper library', icon: <Library />, capability: 'paper_library' }, { key: 'discovery', label: 'Literature discovery', icon: <GraduationCap />, capability: 'discovery' }] },
  { group: 'Research', items: [{ key: 'assistant', label: 'Research assistant', icon: <MessageSquareText />, capability: 'lexical' }, { key: 'reproducibility', label: 'Study comparison', icon: <Table2 />, capability: 'research_desk' }, { key: 'numbers', label: 'Numerical inspection', icon: <FlaskConical />, capability: 'lexical' }] },
  { group: 'Your work', items: [{ key: 'reports', label: 'Evidence reports', icon: <FileText />, capability: 'saved_reports' }, { key: 'history', label: 'Research history', icon: <History />, capability: 'research_conversations' }, { key: 'engine', label: 'Scientific engine', icon: <FlaskConical />, capability: 'research_desk' }] },
];

function App() {
  const [csrf, setCsrf] = useState<string | null>(null);
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspace, setWorkspace] = useState<string>('');
  const [papers, setPapers] = useState<Paper[]>([]);
  const [documentIds, setDocumentIds] = useState<string[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [reports, setReports] = useState<Report[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [thread, setThread] = useState<string | null>(null);
  const [page, setPage] = useState<PageKey>('overview');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [mobileNav, setMobileNav] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [dark, setDark] = useState(false);
  const [filter, setFilter] = useState('');
  const [view, setView] = useState<'grid' | 'table'>('grid');
  const [selectedDocs, setSelectedDocs] = useState<string[]>([]);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadTasks, setUploadTasks] = useState<UploadTask[]>([]);
  const [dragging, setDragging] = useState(false);
  const [query, setQuery] = useState('');
  const [retrieval, setRetrieval] = useState<'lexical' | 'dense' | 'hybrid' | 'adaptive'>('adaptive');
  const [externalConsent, setExternalConsent] = useState(false);
  const [citations, setCitations] = useState<Citation[]>([]);
  const [answerState, setAnswerState] = useState('');
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [readerPage, setReaderPage] = useState(1);
  const [readerPaper, setReaderPaper] = useState<Paper | null>(null);
  const [commandOpen, setCommandOpen] = useState(false);
  const [commandQuery, setCommandQuery] = useState('');
  const [discoveryQuery, setDiscoveryQuery] = useState('');
  const [discoveryProvider, setDiscoveryProvider] = useState('crossref');
  const [discoveryConsent, setDiscoveryConsent] = useState(false);
  const [discoveryResults, setDiscoveryResults] = useState<any[]>([]);
  const [discoveryStatus, setDiscoveryStatus] = useState('');
  const [selectedComparison, setSelectedComparison] = useState<string[]>([]);
  const [comparison, setComparison] = useState<any>(null);
  const [numberCitation, setNumberCitation] = useState<Citation | null>(null);
  const [numberTokens, setNumberTokens] = useState<string[]>([]);
  const [profileOpen, setProfileOpen] = useState(false);
  const [workspaceMenu, setWorkspaceMenu] = useState(false);
  const [createWorkspaceOpen, setCreateWorkspaceOpen] = useState(false);
  const [newWorkspaceName, setNewWorkspaceName] = useState('');
  const [querySearch, setQuerySearch] = useState('');
  const [reportTitle, setReportTitle] = useState('');
  const fileInput = useRef<HTMLInputElement>(null);
  const conversationEnd = useRef<HTMLDivElement>(null);
  const activeWorkspace = workspaces.find((item) => item.id === workspace);
  const readyCount = jobs.filter((job) => job.state === 'ready').length;
  const processingCount = jobs.filter((job) => ['queued', 'processing'].includes(job.state)).length;
  const maxBytes = caps?.pdf_upload?.max_bytes ?? 10 * 1024 * 1024;

  const api = useCallback(async <T,>(path: string, method = 'GET', body?: unknown): Promise<T> => {
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (method !== 'GET' && csrf) headers['X-RPN-CSRF'] = csrf;
    const response = await fetch(path, { method, credentials: 'same-origin', headers, body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store' });
    if (response.status === 204) return undefined as T;
    const type = response.headers.get('content-type') || '';
    const data = type.includes('json') ? await response.json() : null;
    if (!response.ok) throw new Error(data?.error || data?.detail || `Request failed (${response.status})`);
    return data as T;
  }, [csrf]);

  const loadCore = useCallback(async (workspaceId: string, currentCaps = caps) => {
    if (!workspaceId) return;
    const root = `/api/cloud/workspaces/${workspaceId}`;
    const tasks: Promise<void>[] = [];
    if (currentCaps?.paper_library) tasks.push(api<{documents: string[]}>(`${root}/pdfs`).then((value) => setDocumentIds(value.documents)));
    if (currentCaps?.ingestion) tasks.push(api<{jobs: Job[]}>(`${root}/pdfs/ingestion`).then((value) => {
        setJobs(value.jobs);
        setUploadTasks((items) => items.map((item) => {
          if (!item.documentId) return item;
          const state = value.jobs.find((job) => job.document === item.documentId)?.state;
          if (state === 'ready') return { ...item, status: 'ready', file: undefined, progress: 100 };
          if (state === 'failed') return { ...item, status: 'failed', file: undefined, error: 'Document processing failed. Remove it and upload a supported PDF again.' };
          if (state === 'queued' || state === 'processing') return { ...item, status: 'processing', progress: 100 };
          return item;
        }));
      }));
    if (currentCaps?.research_desk) tasks.push(api<Paper[]>(`${root}/research-papers`).then(setPapers));
    if (currentCaps?.saved_reports) tasks.push(api<Report[]>(`${root}/evidence-reports`).then(setReports));
    if (currentCaps?.research_conversations) {
      tasks.push(api<Turn[]>(`${root}/research-history`).then((value) => {
        setTurns(value.sort((a, b) => a.created_at.localeCompare(b.created_at)));
      }));
    }
    const results = await Promise.allSettled(tasks);
    const rejected = results.find((result): result is PromiseRejectedResult => result.status === 'rejected');
    if (rejected) throw rejected.reason;
  }, [api, caps]);

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const [session, capabilities, rows] = await Promise.all([
          api<{csrf: string | null}>('/api/cloud/session'),
          api<Capabilities>('/api/cloud/capabilities'),
          api<Workspace[]>('/api/cloud/workspaces'),
        ]);
        if (!live) return;
        if (!session.csrf) { location.replace('/sign-in'); return; }
        setCsrf(session.csrf); setCaps(capabilities); setWorkspaces(rows);
        const remembered = localStorage.getItem('rpn.active-workspace');
        const active = rows.find((item) => item.id === remembered) || rows[0];
        if (active) { setWorkspace(active.id); setDark(active.theme === 'dark'); await loadCore(active.id, capabilities); }
      } catch (cause) { if (live) setError(cause instanceof Error ? cause.message : 'Could not open this workspace.'); }
      finally { if (live) setLoading(false); }
    })();
    return () => { live = false; };
  }, []);

  useEffect(() => { document.documentElement.dataset.theme = dark ? 'dark' : 'light'; }, [dark]);
  useEffect(() => { conversationEnd.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [turns, citations]);
  useEffect(() => {
    if (!workspace || !caps?.ingestion || !jobs.some((item) => ['queued', 'processing'].includes(item.state))) return;
    const timer = window.setInterval(() => { void loadCore(workspace).catch((cause) => setError(cause.message)); }, 2500);
    return () => window.clearInterval(timer);
  }, [workspace, caps, jobs, loadCore]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setCommandOpen(true); }
      if (event.key === 'Escape') { setCommandOpen(false); setMobileNav(false); setWorkspaceMenu(false); setCreateWorkspaceOpen(false); }
    };
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey);
  }, []);

  const refresh = async () => { if (workspace) await loadCore(workspace); };
  const go = (next: PageKey) => { if (next !== 'library' && next !== 'assistant') setReaderPaper(null); setPage(next); setMobileNav(false); setError(''); setNotice(''); };
  const switchWorkspace = async (id: string) => {
    setWorkspace(id); localStorage.setItem('rpn.active-workspace', id); setPage('overview'); setThread(null); setTurns([]); setCitations([]); setActiveCitation(null); setReaderPaper(null); setNumberCitation(null); setSelectedDocs([]); setPapers([]); setDocumentIds([]); setJobs([]); setReports([]); setUploadTasks([]); setLoading(true);
    try { await loadCore(id); } catch (cause) { setError(cause instanceof Error ? cause.message : 'Workspace could not be loaded.'); } finally { setLoading(false); }
  };
  const createWorkspace = async (event: React.FormEvent) => {
    event.preventDefault();
    const title = newWorkspaceName.trim();
    if (!title) return;
    try {
      const created = await api<Workspace>('/api/cloud/workspaces', 'POST', { title, theme: dark ? 'dark' : 'light' });
      setWorkspaces((rows) => [...rows, created]); setCreateWorkspaceOpen(false); setNewWorkspaceName('');
      await switchWorkspace(created.id); setNotice('Private workspace created.');
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not create workspace.'); }
  };
  const signOut = async () => { try { await api('/api/cloud/sign-out', 'POST', {}); } finally { location.replace('/sign-in'); } };
  const changeTheme = async () => {
    const next = !dark; setDark(next);
    if (activeWorkspace) { try { await api(`/api/cloud/workspaces/${workspace}`, 'PATCH', { title: activeWorkspace.title, theme: next ? 'dark' : 'light' }); setWorkspaces((rows) => rows.map((row) => row.id === workspace ? { ...row, theme: next ? 'dark' : 'light' } : row)); } catch (cause) { setError(cause instanceof Error ? cause.message : 'Theme preference was not saved.'); } }
  };

  const uploadOne = (file: File, taskId: string) => new Promise<string>((resolve, reject) => {
    if (!workspace || !csrf) { reject(new Error('Your session ended. Sign in again.')); return; }
    const request = new XMLHttpRequest(); request.open('POST', `/api/cloud/workspaces/${workspace}/pdfs`); request.withCredentials = true;
    request.setRequestHeader('Content-Type', 'application/pdf'); request.setRequestHeader('X-RPN-CSRF', csrf); request.timeout = 45000;
    request.upload.onprogress = (event) => { if (event.lengthComputable) updateTask(taskId, { progress: Math.round(event.loaded / event.total * 100), status: 'uploading' }); };
    request.onload = () => {
      if (request.status === 201 || request.status === 202) {
        let documentId = '';
        try { documentId = JSON.parse(request.responseText).id || ''; } catch { /* malformed success payload */ }
        if (!documentId) { reject(new Error('The server accepted this PDF but did not return its document ID. Refresh the library.')); return; }
        updateTask(taskId, { progress: 100, status: 'processing', documentId }); resolve(documentId); return;
      }
      let detail = ''; try { detail = JSON.parse(request.responseText).error || ''; } catch { /* proxy error */ }
      if (request.status === 413) detail = `This PDF exceeds the ${formatBytes(maxBytes)} upload limit.`;
      reject(new Error(detail || `Upload failed (${request.status}).`));
    };
    request.onerror = () => reject(new Error('Network error. Check your connection and retry.'));
    request.ontimeout = () => reject(new Error('Upload timed out. Retry on a stable connection.'));
    request.send(file);
  });
  const updateTask = (id: string, patch: Partial<UploadTask>) => setUploadTasks((items) => items.map((item) => item.id === id ? { ...item, ...patch } : item));
  const processFiles = async (files: File[]) => {
    const queue = files.slice(0, 10).map((file) => ({ id: crypto.randomUUID(), name: file.name, size: file.size, file, progress: 0, status: 'queued' as const }));
    if (files.length > 10) setError('Choose up to 10 papers in one upload batch.');
    setUploadTasks(queue);
    for (const [index, task] of queue.entries()) {
      const file = files[index];
      if (!(file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf'))) { updateTask(task.id, { status: 'failed', error: 'Choose a PDF file.' }); continue; }
      if (file.size > maxBytes) { updateTask(task.id, { status: 'failed', error: `Exceeds ${formatBytes(maxBytes)}.` }); continue; }
      if (file.size < 8) { updateTask(task.id, { status: 'failed', error: 'File is too small to be a valid PDF.' }); continue; }
      try {
        const id = await uploadOne(file, task.id);
        if (documentIds.includes(id)) updateTask(task.id, { status: 'ready', file: undefined, progress: 100, documentId: id, error: 'This PDF is already present in this workspace.' });
        else updateTask(task.id, { documentId: id, file: undefined });
      } catch (cause) { updateTask(task.id, { status: 'failed', error: cause instanceof Error ? cause.message : 'Upload failed.' }); }
    }
    await refresh().catch((cause) => setError(cause.message));
  };
  const retryUpload = async (task: UploadTask) => {
    if (!task.file) { setNotice('The failed upload bytes are no longer held in memory. Select the PDF again to retry.'); setUploadOpen(true); return; }
    updateTask(task.id, { status: 'queued', error: undefined, progress: 0 });
    try { const id = await uploadOne(task.file, task.id); updateTask(task.id, { documentId: id, status: 'processing' }); await refresh(); }
    catch (cause) { updateTask(task.id, { status: 'failed', error: cause instanceof Error ? cause.message : 'Retry failed.' }); }
  };

  const selectCitation = (citation: Citation) => {
    setActiveCitation(citation); setReaderPaper(papers.find((paper) => paper.id === citation.paper_id) || null); setReaderPage(citation.page);
  };
  const askResearch = async (event: React.FormEvent) => {
    event.preventDefault(); if (!query.trim() || !workspace) return;
    setBusy(true); setError(''); setCitations([]); setAnswerState('Searching your selected papers…');
    const question = query.trim(); setQuery('');
    try {
      if (caps?.gemini && externalConsent && !selectedDocs.length) throw new Error('Select at least one paper before sending excerpts to Gemini.');
      const result = await api<any>(`/api/cloud/workspaces/${workspace}/research-assistant`, 'POST', {
        query: question, allow_external: Boolean(caps?.gemini && externalConsent), retrieval,
        document_ids: selectedDocs, save_turn: Boolean(caps?.research_conversations), thread_id: thread,
      });
      const evidence = (result.evidence || []) as Citation[];
      const currentThread = result.thread_id || thread;
      if (currentThread) setThread(currentThread);
      const item: Turn = { thread_id: currentThread || '', question, answer: result.answer || '', citation_ids: evidence.map((row) => row.id), created_at: new Date().toISOString() };
      setCitations(evidence);
      setAnswerState(result.mode === 'external' ? 'Gemini answer · source support has not been independently verified' : result.evidence_state === 'insufficient' ? 'No matching evidence was found in the selected library.' : result.external_unavailable ? 'AI service unavailable · showing retrieved evidence only.' : 'Retrieved candidates · scientific support has not been verified.');
      if (evidence[0]) { setActiveCitation(evidence[0]); setReaderPaper(papers.find((paper) => paper.id === evidence[0].paper_id) || null); setReaderPage(evidence[0].page); }
      if (currentThread && caps?.research_conversations) {
        const history = await api<Turn[]>(`/api/cloud/workspaces/${workspace}/research-history`);
        setTurns(history.sort((a, b) => a.created_at.localeCompare(b.created_at)));
      } else setTurns((rows) => [...rows, item]);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Research request failed.'); setAnswerState('The request did not complete.'); }
    finally { setBusy(false); }
  };
  const newConversation = () => { setThread(null); setTurns([]); setCitations([]); setAnswerState('New conversation · choose sources and ask a question.'); go('assistant'); };
  const resumeConversation = (turn: Turn) => {
    const entries = turns.filter((item) => item.thread_id === turn.thread_id); setThread(turn.thread_id); setTurns(entries); setCitations([]); setAnswerState('Conversation restored from this workspace.'); go('assistant');
  };
  const deleteConversation = async (id: string) => { if (!workspace || !window.confirm('Delete this conversation?')) return; try { await api(`/api/cloud/workspaces/${workspace}/research-history/${id}`, 'DELETE'); setTurns((rows) => rows.filter((row) => row.thread_id !== id)); if (thread === id) newConversation(); } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not delete conversation.'); } };
  const searchDiscovery = async (event: React.FormEvent) => {
    event.preventDefault(); setDiscoveryStatus('Searching provider metadata…'); setDiscoveryResults([]);
    try { const result = await api<any>(`/api/cloud/workspaces/${workspace}/discovery`, 'POST', { allow_external: discoveryConsent, filters: { query: discoveryQuery, providers: [discoveryProvider] } }); setDiscoveryResults(result.records || []); setDiscoveryStatus(result.records?.length ? `${result.records.length} provider records returned.` : 'No matching provider records.'); }
    catch (cause) { setDiscoveryStatus(cause instanceof Error ? cause.message : 'Provider search failed.'); }
  };
  const compareStudies = async () => {
    if (selectedComparison.length < 1) { setError('Select one or more papers to compare.'); return; }
    setBusy(true); setError('');
    try { setComparison(await api(`/api/cloud/workspaces/${workspace}/reporting-comparison`, 'POST', { paper_ids: selectedComparison })); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Comparison failed.'); }
    finally { setBusy(false); }
  };
  const inspectNumbers = async (citation: Citation) => {
    setNumberCitation(citation); setNumberTokens([]);
    try { const result = await api<{tokens: string[]}>(`/api/cloud/workspaces/${workspace}/evidence/${encodeURIComponent(citation.id)}/numbers`); setNumberTokens(result.tokens); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Number inspection failed.'); }
  };
  const indexCitation = async (citation: Citation) => {
    if (!workspace || !caps?.gemini || !externalConsent) { setError('Enable Gemini and explicitly consent before indexing a source passage externally.'); return; }
    try { await api(`/api/cloud/workspaces/${workspace}/embeddings`, 'POST', { citation_id: citation.id, allow_external: true }); setNotice('Verified passage added to the workspace semantic index.'); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Semantic indexing failed.'); }
  };
  const createReport = async () => {
    const title = reportTitle.trim() || querySearch.trim().slice(0, 100);
    if (!title || !querySearch.trim()) return;
    try { await api(`/api/cloud/workspaces/${workspace}/evidence-reports`, 'POST', { title, query: querySearch.trim() }); setQuerySearch(''); setReportTitle(''); await refresh(); setNotice('Evidence report saved with current matching citations.'); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not save report.'); }
  };
  const exportSavedReport = async (report: Report, format: 'json' | 'md') => {
    try {
      const full = await api<any>(`/api/cloud/workspaces/${workspace}/evidence-reports/${report.id}`);
      const sources = Array.isArray(full.evidence) ? full.evidence as Citation[] : [];
      let contents: string;
      let mime: string;
      if (format === 'json') {
        contents = JSON.stringify(full, null, 2);
        mime = 'application/json;charset=utf-8';
      } else {
        const escape = (value: string) => value.replace(/[\\`*_{}\[\]<>()#+.!|]/g, '\\$&');
        const evidence = sources.map((source, index) => {
          const paper = papers.find((item) => item.id === source.paper_id);
          const quoted = source.quote.split(/\r?\n/).map((line: string) => `> ${line}`).join('\n');
          return `### Evidence ${index + 1}\n\n${quoted}\n\nSource: ${escape(paper?.title || paper?.filename || 'Research paper')}, page ${source.page}. Citation ID: \`${source.id}\`.`;
        }).join('\n\n');
        contents = `# ${escape(full.title)}\n\n**Research question:** ${escape(full.query)}\n\n**Source records:** ${sources.length}\n\n## Retrieved evidence\n\n${evidence || 'No source passages remain available.'}\n\n## Scope and limitations\n\nThis export contains saved retrieved evidence. Retrieval does not establish scientific support or consensus.`;
        mime = 'text/markdown;charset=utf-8';
      }
      const blob = new Blob([contents], { type: mime });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a'); link.href = url;
      link.download = `evidence-${report.id}.${format}`; link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Report export failed.'); }
  };
  const deletePaper = async (paper: Paper) => {
    if (!paper.document_id || !window.confirm(`Delete “${paper.title || paper.filename}” and its linked research evidence?`)) return;
    try { await api(`/workspaces/${workspace}/pdfs/${paper.document_id}`, 'DELETE'); setPapers((rows) => rows.filter((item) => item.document_id !== paper.document_id)); setDocumentIds((rows) => rows.filter((id) => id !== paper.document_id)); setTurns((rows) => rows.filter((turn) => turn.citation_ids.every((id) => id.split('.')[0] !== paper.id))); if (activeCitation?.paper_id === paper.id) setActiveCitation(null); await refresh(); setNotice('Paper and linked evidence were removed from this workspace.'); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Document could not be deleted.'); }
  };

  const visiblePapers = useMemo(() => papers.filter((paper) => `${paper.title || ''} ${paper.filename} ${paper.authors || ''} ${paper.doi || ''}`.toLocaleLowerCase().includes(filter.toLocaleLowerCase())), [papers, filter]);
  const groupedTurns = useMemo(() => { const map = new Map<string, Turn[]>(); for (const turn of turns) { const key = turn.thread_id || 'unsaved'; map.set(key, [...(map.get(key) || []), turn]); } return [...map.entries()].map(([id, items]) => ({ id, items, latest: items.at(-1)! })).sort((a, b) => b.latest.created_at.localeCompare(a.latest.created_at)); }, [turns]);
  const navItems = NAV.flatMap((group) => group.items).filter((item) => !item.capability || caps?.[item.capability] !== false);
  const title = NAV.flatMap((group) => group.items).find((item) => item.key === page)?.label || 'Overview';
  const filteredCommands = navItems.filter((item) => item.label.toLocaleLowerCase().includes(commandQuery.toLocaleLowerCase()));

  if (loading) return <div className="boot-screen"><div className="brand-lockup"><span className="brand-symbol"><BookOpen size={21}/></span><span>Research Paper <b>Navigator</b></span></div><LoaderCircle className="spin" size={22}/><p>Opening your private research workspace…</p></div>;
  if (!csrf) return <div className="boot-screen"><ShieldCheck size={30}/><h1>Sign in to continue</h1><a className="button primary" href="/sign-in">Continue to sign in</a></div>;

  return <div className={`app-shell ${collapsed ? 'nav-collapsed' : ''} ${mobileNav ? 'mobile-nav-open' : ''}`}>
    <aside className="sidebar" aria-label="Main navigation">
      <div className="brand-lockup"><span className="brand-symbol"><BookOpen size={20}/></span><span className="brand-wordmark">Research <b>Navigator</b></span><button className="ghost icon-only collapse-control" aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'} onClick={() => setCollapsed(!collapsed)}>{collapsed ? <PanelLeftOpen/> : <PanelLeftClose/>}</button><button className="ghost icon-only mobile-nav-close" aria-label="Close mobile navigation" onClick={() => setMobileNav(false)}><X size={18}/></button></div>
      <div className="workspace-picker"><button className="workspace-select" disabled={loading} onClick={() => setWorkspaceMenu((open) => !open)} aria-expanded={workspaceMenu} aria-haspopup="menu" aria-label="Switch workspace"><span className="workspace-avatar">{(activeWorkspace?.title || 'R').slice(0, 1).toUpperCase()}</span><span className="workspace-select-label"><small>Workspace</small><strong>{activeWorkspace?.title || 'My research'}</strong></span><ChevronDown size={15}/></button><button className="icon-button new-workspace" aria-label="Create workspace" onClick={() => setCreateWorkspaceOpen(true)}><Plus size={16}/></button>{workspaceMenu && <div className="workspace-menu" role="menu" aria-label="Research workspaces">{workspaces.map((row) => <button role="menuitem" key={row.id} className={row.id === workspace ? 'current' : ''} onClick={() => { setWorkspaceMenu(false); if (row.id !== workspace) void switchWorkspace(row.id); }}><span className="workspace-avatar">{row.title.slice(0, 1).toUpperCase()}</span><span><b>{row.title}</b><small>{row.id === workspace ? 'Current workspace' : 'Private workspace'}</small></span>{row.id === workspace && <Check size={15}/>}</button>)}<button role="menuitem" className="workspace-create-item" onClick={() => { setWorkspaceMenu(false); setCreateWorkspaceOpen(true); }}><Plus size={16}/> Create workspace</button></div>}</div>
      <button className="global-search" onClick={() => { setCommandQuery(''); setCommandOpen(true); }}><Search size={16}/><span>Search workspace</span><kbd>⌘ K</kbd></button>
      <nav className="nav-groups">{NAV.map((group) => { const items = group.items.filter((item) => !item.capability || caps?.[item.capability] !== false); if (!items.length) return null; return <div className="nav-group" key={group.group}><p className="nav-heading">{group.group}</p>{items.map((item) => <button key={item.key} className={`nav-link ${page === item.key ? 'active' : ''}`} onClick={() => go(item.key)} aria-current={page === item.key ? 'page' : undefined}><Icon>{item.icon}</Icon><span className="nav-label">{item.label}</span></button>)}</div>; })}</nav>
      <div className="sidebar-bottom"><div className="privacy-note"><ShieldCheck size={16}/><span><b>Private workspace</b><small>Your sources stay scoped to this account.</small></span></div><button className="profile-button" onClick={() => setProfileOpen(!profileOpen)}><span className="profile-avatar">R</span><span className="profile-text"><b>Researcher</b><small>Account settings</small></span><MoreHorizontal size={18}/></button>{profileOpen && <div className="profile-popover"><button onClick={() => { go('settings'); setProfileOpen(false); }}><Settings2 size={16}/>Account & workspace</button><button onClick={() => void signOut()}><LogOut size={16}/>Sign out</button></div>}</div>
    </aside>
    {mobileNav && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileNav(false)}/>}
    <main className="main-area">
      <header className="topbar"><div className="topbar-start"><button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Menu/></button><div className="breadcrumbs"><span>{activeWorkspace?.title || 'Workspace'}</span><ChevronRight size={14}/><strong>{title}</strong></div></div><div className="topbar-actions"><button className="icon-button theme-button" aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'} onClick={() => void changeTheme()}>{dark ? <Sun/> : <Moon/>}</button><button className="top-avatar" aria-label="Account menu" onClick={() => setProfileOpen(!profileOpen)}>R</button></div></header>
      <div className="content-scroll"><div className="content-wrap">
        {error && <div className="notice error" role="alert"><CircleHelp size={17}/><span>{error}</span><button aria-label="Dismiss" onClick={() => setError('')}><X size={15}/></button></div>}
        {notice && <div className="notice success" role="status"><Check size={16}/><span>{notice}</span><button aria-label="Dismiss" onClick={() => setNotice('')}><X size={15}/></button></div>}
        {page === 'overview' && <section className="dashboard-page"><div className="page-intro"><div><p className="eyebrow">YOUR RESEARCH SPACE</p><h1>Good research starts with a better question.</h1><p>Bring your papers together, find the evidence, and keep every result connected to its source.</p></div>{papers.length > 0 && <button className="button primary" onClick={() => { go('library'); setUploadOpen(true); }}><FilePlus2 size={17}/> Add papers</button>}</div>
          <form className="research-launch" onSubmit={(event) => { event.preventDefault(); go('assistant'); setQuery(querySearch); setQuerySearch(''); }}><div className="launch-icon"><Sparkles size={19}/></div><div className="launch-field"><label htmlFor="launch-query">Start with a research question</label><input id="launch-query" value={querySearch} onChange={(e) => setQuerySearch(e.target.value)} placeholder="What does the evidence say about…" maxLength={300}/><div className="launch-footer"><span><BookOpen size={14}/>{papers.length ? `${papers.length} papers in this workspace` : 'Add papers to ground your research'}</span><button className="button primary" type="submit" disabled={!querySearch.trim()}><span>Explore evidence</span><ArrowRight size={15}/></button></div></div></form>
          {!papers.length ? <div className="onboarding"><div className="onboarding-art"><div className="paper-stack"><span><FileText size={19}/></span><span><FileText size={19}/></span><span><FileText size={19}/></span></div><Sparkles size={21}/></div><div><p className="eyebrow">A WORKSPACE BUILT AROUND SOURCES</p><h2>Your library is ready for its first paper.</h2><p>Upload a research PDF to search exact passages, inspect citations, and compare reported methods across studies.</p><button className="button secondary" onClick={() => { go('library'); setUploadOpen(true); }}><Upload size={16}/> Upload a research paper</button></div></div> : <div className="dashboard-columns"><section className="section-block"><div className="section-heading"><div><p className="eyebrow">SOURCE LIBRARY</p><h2>Recently added papers</h2></div><button className="text-link" onClick={() => go('library')}>View library <ArrowRight size={14}/></button></div><div className="recent-paper-list">{papers.slice(0, 4).map((paper) => <PaperRow key={paper.id} paper={paper} open={() => openPaper(paper, setReaderPaper, setReaderPage, go)} busyDelete={() => void deletePaper(paper)}/>)}</div></section><aside className="activity-card"><div className="section-heading"><div><p className="eyebrow">WORKSPACE AT A GLANCE</p><h2>Research activity</h2></div><Activity size={17}/></div><div className="stat-line"><span>Indexed papers</span><strong>{papers.length}</strong></div><div className="stat-line"><span>Ready for search</span><strong>{readyCount}</strong></div><div className="stat-line"><span>Processing</span><strong>{processingCount}</strong></div><div className="stat-line"><span>Saved research turns</span><strong>{groupedTurns.length}</strong></div><div className="activity-rule"/><p className="activity-foot"><ShieldCheck size={15}/> Evidence results remain scoped to this workspace.</p></aside></div>}
          <div className="tool-strip"><button onClick={() => go('discovery')}><GraduationCap/><span><b>Discover literature</b><small>Search Crossref or arXiv metadata</small></span><ArrowRight/></button><button onClick={() => go('reproducibility')}><Table2/><span><b>Compare study reporting</b><small>Inspect cited reporting signals</small></span><ArrowRight/></button><button onClick={() => go('reports')}><FileText/><span><b>Evidence reports</b><small>Save and revisit source-backed results</small></span><ArrowRight/></button></div>
        </section>}

        {page === 'library' && <section className="library-page"><div className="page-intro compact"><div><p className="eyebrow">WORKSPACE SOURCES</p><h1>Paper library</h1><p>Research PDFs and their indexed evidence, kept in this private workspace.</p></div>{papers.length > 0 && <button className="button primary" onClick={() => setUploadOpen(true)} disabled={!caps?.pdf_upload}><Upload size={16}/> Upload papers</button>}</div>
          {!caps?.pdf_upload && <div className="notice warning"><CircleHelp size={17}/>PDF uploads are not enabled for this deployment.</div>}
          <div className="library-toolbar"><label className="input-search"><Search size={16}/><input aria-label="Search papers" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Search title, author, or DOI"/></label><div className="toolbar-right"><span className="library-total">{papers.length} {papers.length === 1 ? 'paper' : 'papers'}</span><button className={`icon-button ${view === 'grid' ? 'selected' : ''}`} aria-label="Grid view" onClick={() => setView('grid')}><Grid2X2 size={17}/></button><button className={`icon-button ${view === 'table' ? 'selected' : ''}`} aria-label="Table view" onClick={() => setView('table')}><Table2 size={17}/></button></div></div>
          {uploadTasks.length > 0 && <section className="upload-queue" aria-label="Upload queue"><div className="queue-heading"><div><p className="eyebrow">UPLOAD ACTIVITY</p><h2>Document processing</h2></div><button className="ghost icon-only" aria-label="Clear completed uploads" onClick={() => setUploadTasks((items) => items.filter((item) => !['ready', 'failed'].includes(item.status)))}><X size={17}/></button></div>{uploadTasks.map((task) => <div className="upload-task" key={task.id}><div className={`task-icon ${task.status}`}><FileText size={17}/></div><div className="task-main"><div className="task-title"><b>{task.name}</b><span>{formatBytes(task.size)}</span></div><progress className="task-progress-native" aria-label={`${task.name} upload progress`} value={task.progress} max="100"/><small>{task.error || taskStatus(task.status)}</small></div>{task.status === 'failed' && <button className="text-link" onClick={() => void retryUpload(task)}>{task.file ? 'Retry' : 'Upload again'}</button>}{task.status === 'ready' && <Check className="state-check" size={17}/>}</div>)}</section>}
          {papers.length === 0 ? <div className="library-empty"><div className="empty-illustration"><Library size={28}/><span><Plus size={14}/></span></div><h2>Your research library starts here</h2><p>Upload one or more research PDFs. Processing status and source citations will appear as the documents are indexed.</p><button className="button primary" onClick={() => setUploadOpen(true)} disabled={!caps?.pdf_upload}><Upload size={16}/> Choose research PDFs</button><small>PDF · up to {formatBytes(maxBytes)} each · {caps?.pdf_upload?.max_pages || '—'} pages max</small></div> : visiblePapers.length === 0 ? <div className="empty-filter"><Search/><p>No papers match “{filter}”.</p><button className="text-link" onClick={() => setFilter('')}>Clear search</button></div> : view === 'grid' ? <div className="paper-grid">{visiblePapers.map((paper) => <PaperCard key={paper.id} paper={paper} jobs={jobs} selected={selectedComparison.includes(paper.id)} toggle={() => setSelectedComparison((rows) => rows.includes(paper.id) ? rows.filter((id) => id !== paper.id) : [...rows, paper.id])} open={() => openPaper(paper, setReaderPaper, setReaderPage, go)} ask={() => { setSelectedDocs([paper.document_id || ''].filter(Boolean)); setReaderPaper(paper); go('assistant'); }} remove={() => void deletePaper(paper)} />)}</div> : <div className="paper-table-wrap"><table className="paper-table"><thead><tr><th>Paper</th><th>Authors</th><th>Pages</th><th>Processing</th><th><span className="sr-only">Actions</span></th></tr></thead><tbody>{visiblePapers.map((paper) => <tr key={paper.id}><td><button className="paper-title-button" onClick={() => openPaper(paper, setReaderPaper, setReaderPage, go)}><span className="doc-icon"><FileText size={17}/></span><span><b>{paper.title || paper.filename}</b><small>{paper.doi || paper.filename}</small></span></button></td><td>{paper.authors || '—'}</td><td>{paper.page_count}</td><td><StatusBadge state={jobFor(paper, jobs)?.state || 'ready'}/></td><td><button className="icon-button" aria-label={`Delete ${paper.title || paper.filename}`} onClick={() => void deletePaper(paper)}><Trash2 size={16}/></button></td></tr>)}</tbody></table></div>}
          {readerPaper && <ReaderPanel paper={readerPaper} page={readerPage} setPage={setReaderPage} citation={activeCitation} workspace={workspace} close={() => { setReaderPaper(null); setActiveCitation(null); }} caps={caps}/>}
          {processingCount > 0 && <div className="processing-banner"><LoaderCircle size={16} className="spin"/> {processingCount} {processingCount === 1 ? 'paper is' : 'papers are'} being indexed. This page refreshes automatically.</div>}
        </section>}

        {page === 'assistant' && <section className="assistant-page"><div className="assistant-header"><div><p className="eyebrow">EVIDENCE-GROUNDED RESEARCH</p><h1>Research assistant</h1><p>Ask a question across your selected papers. Inspect each retrieved passage before drawing a conclusion.</p></div><button className="button secondary" onClick={newConversation}><Plus size={16}/> New conversation</button></div>
          <div className="research-desk"><aside className="desk-sources"><div className="desk-pane-heading"><div><p className="eyebrow">SOURCE SET</p><h2>Research papers</h2></div><span className="count-pill">{papers.length}</span></div><label className="input-search small"><Search size={14}/><input aria-label="Filter source papers" placeholder="Find a paper" value={filter} onChange={(e) => setFilter(e.target.value)}/></label><div className="source-check-list">{papers.filter((paper) => `${paper.title || ''} ${paper.authors || ''}`.toLowerCase().includes(filter.toLowerCase())).map((paper) => <label key={paper.id} className="source-check"><input type="checkbox" checked={selectedDocs.includes(paper.document_id || '')} disabled={!paper.document_id} onChange={(event) => setSelectedDocs((rows) => event.target.checked ? [...rows, paper.document_id!].filter(Boolean) : rows.filter((id) => id !== paper.document_id))}/><span className="mini-doc"><FileText size={15}/></span><span className="source-check-title"><b>{paper.title || paper.filename}</b><small>{paper.authors || `${paper.page_count} pages`}</small></span></label>)}</div><button className="text-link source-manage" onClick={() => go('library')}>Manage paper library <ArrowRight size={14}/></button><div className="source-scope-note"><ShieldCheck size={15}/><span>Only this workspace’s documents are available as sources.</span></div></aside>
            <section className="conversation-pane"><div className="conversation-top"><div><span className={`provider-dot ${caps?.gemini && externalConsent ? 'active' : ''}`}/><b>{caps?.gemini ? 'Gemini available' : 'Evidence search'}</b><small>{caps?.gemini ? 'External processing is opt-in' : 'AI provider unavailable for this session'}</small></div><button className="icon-button" aria-label="Clear current conversation" onClick={newConversation}><Plus size={17}/></button></div><details className="mobile-source-picker"><summary><BookOpen size={14}/> Source set · {selectedDocs.length} selected <ChevronDown size={13}/></summary><div className="mobile-source-options">{papers.map((paper) => <label key={paper.id}><input type="checkbox" checked={selectedDocs.includes(paper.document_id || '')} disabled={!paper.document_id} onChange={(event) => setSelectedDocs((rows) => event.target.checked ? [...rows, paper.document_id!].filter(Boolean) : rows.filter((id) => id !== paper.document_id))}/><span><b>{paper.title || paper.filename}</b><small>{paper.authors || `${paper.page_count} pages`}</small></span></label>)}</div></details><div className="conversation-scroll">{!turns.length && !busy ? <div className="assistant-welcome"><div className="welcome-symbol"><Sparkles size={21}/></div><p className="eyebrow">ASK YOUR PAPERS</p><h2>What are you trying to understand?</h2><p>Ask about a method, result, limitation, or difference between studies. Answers are tied to exact passages from your library.</p><div className="suggestion-chips">{['Compare the study methods', 'What limitations are reported?', 'Which outcomes were measured?'].map((suggestion) => <button key={suggestion} onClick={() => setQuery(suggestion)}>{suggestion}<ArrowRight size={13}/></button>)}</div></div> : <div className="turn-list">{turns.map((turn, index) => <article className="turn" key={`${turn.thread_id}-${turn.created_at}-${index}`}><div className="turn-question"><span className="profile-avatar tiny">R</span><p>{turn.question}</p></div>{turn.answer && <div className="turn-answer"><div className="answer-label"><Sparkles size={15}/><b>Gemini response</b><span>Unverified interpretation</span></div><p>{turn.answer}</p></div>}{turn.citation_ids.map((id) => { const found = citations.find((item) => item.id === id); const paper = papers.find((item) => item.id === id.split('.')[0]); const pageNo = Number(id.split('.')[1]) || 1; return <button className="inline-citation" key={id} onClick={() => found ? selectCitation(found) : paper && paper.document_id && setActiveCitation({ id, paper_id: paper.id, document_id: paper.document_id, page: pageNo, section: null, quote: 'Open this exact stored citation to inspect its highlighted source page.', provenance: 'server_verified' })}><BookOpen size={13}/> Evidence {turn.citation_ids.indexOf(id) + 1} · p. {found?.page || pageNo}</button>; })}</article>)}</div>}
              {busy && <div className="thinking"><span/><span/><span/> Finding evidence in your sources…</div>}{answerState && !busy && <p className="evidence-state"><ShieldCheck size={14}/>{answerState}</p>}
          {citations.length > 0 && <section className="evidence-results"><div className="evidence-results-heading"><div><p className="eyebrow">RETRIEVED SOURCES</p><h3>{citations.length} exact passages</h3></div><span className="candidate-badge">Candidates · review support</span></div>{citations.map((citation, index) => <article className={`evidence-quote ${activeCitation?.id === citation.id ? 'current' : ''}`} key={citation.id}><button className="evidence-open" onClick={() => selectCitation(citation)}><span className="evidence-number">{index + 1}</span><span><q>{citation.quote}</q><small>{papers.find((paper) => paper.id === citation.paper_id)?.title || 'Research paper'} · page {citation.page}{citation.section ? ` · ${citation.section}` : ''}</small></span><ChevronRight size={15}/></button>{caps?.gemini && <button className="index-passage" onClick={() => void indexCitation(citation)} disabled={!externalConsent} title={externalConsent ? 'Send this verified passage to the external embedding provider' : 'First enable external processing consent'}>Add to semantic index</button>}</article>)}</section>}
              <div ref={conversationEnd}/></div>
              <form className="composer" onSubmit={(event) => void askResearch(event)}><label className="sr-only" htmlFor="research-question">Ask a research question</label><textarea id="research-question" value={query} onChange={(event) => setQuery(event.target.value)} rows={2} maxLength={300} placeholder="Ask about findings, methods, or study context…" disabled={busy}/><div className="composer-controls"><div className="composer-options"><label className="select-wrap"><Filter size={14}/><select value={retrieval} onChange={(event) => setRetrieval(event.target.value as typeof retrieval)} aria-label="Retrieval strategy"><option value="adaptive">Adaptive retrieval</option><option value="lexical">Keyword retrieval</option><option value="dense">Semantic retrieval</option><option value="hybrid">Hybrid retrieval</option></select></label>{caps?.gemini && <label className="consent-toggle"><input type="checkbox" checked={externalConsent} onChange={(event) => setExternalConsent(event.target.checked)}/><span>Allow Gemini to process selected excerpts</span></label>}</div><button className="send-button" disabled={!query.trim() || busy || Boolean(caps?.gemini && externalConsent && !selectedDocs.length)} aria-label="Send research question"><Send size={16}/></button></div>{caps?.gemini && externalConsent && <p className="privacy-warning">Selected verified excerpts and this question will be sent to Google AI Studio. Use only content you are authorized to share.</p>}</form>
            </section>
            <aside className="evidence-inspector"><div className="inspector-head"><div><p className="eyebrow">SOURCE INSPECTOR</p><h2>{activeCitation ? `Page ${activeCitation.page}` : 'PDF reader'}</h2></div>{activeCitation && <button className="icon-button" aria-label="Close source inspector" onClick={() => setActiveCitation(null)}><PanelRightClose size={17}/></button>}</div>{activeCitation && <div className="inspector-quote"><span>EXACT SOURCE PASSAGE</span><blockquote>{activeCitation.quote}</blockquote><small>{papers.find((paper) => paper.id === activeCitation.paper_id)?.title || 'Research paper'}</small><button className="button secondary full" onClick={() => void inspectNumbers(activeCitation)}><FlaskConical size={15}/> Inspect written numbers</button></div>}
              {readerPaper ? <ReaderPanel paper={readerPaper} page={readerPage} setPage={setReaderPage} citation={activeCitation} workspace={workspace} caps={caps} close={() => setReaderPaper(null)} compact/> : activeCitation ? <ReaderPanel paper={papers.find((paper) => paper.id === activeCitation.paper_id) || null} page={readerPage} setPage={setReaderPage} citation={activeCitation} workspace={workspace} caps={caps} close={() => setActiveCitation(null)} compact/> : <div className="inspector-empty"><div className="reader-placeholder"><BookOpen size={26}/><span>PDF</span></div><h3>Evidence, in context</h3><p>Choose a citation to open its page preview and exact highlighted region here.</p><button className="text-link" onClick={() => go('library')}>Open paper library <ArrowRight size={14}/></button></div>}
              {numberCitation && <div className="number-inspector"><div className="section-heading"><h3>Written values</h3><button className="icon-button" onClick={() => setNumberCitation(null)} aria-label="Close numeric inspection"><X size={15}/></button></div><p>Values transcribed from this passage; units and statistical validity are not assessed.</p>{numberTokens.length ? <div className="number-chips">{numberTokens.map((value, index) => <span key={`${value}-${index}`}>{value}</span>)}</div> : <small>No written numeric tokens found.</small>}</div>}
            </aside>
          </div>
        </section>}

        {page === 'discovery' && <section className="discovery-page"><div className="page-intro compact"><div><p className="eyebrow">ACADEMIC METADATA</p><h1>Discover literature</h1><p>Search provider metadata, inspect abstracts, and decide which papers to pursue.</p></div></div><form className="discovery-form" onSubmit={(event) => void searchDiscovery(event)}><label className="input-search"><Search size={17}/><input value={discoveryQuery} onChange={(event) => setDiscoveryQuery(event.target.value)} placeholder="Topic, paper title, or DOI" maxLength={300} required/></label><select value={discoveryProvider} onChange={(event) => setDiscoveryProvider(event.target.value)} aria-label="Academic provider"><option value="crossref">Crossref</option><option value="arxiv">arXiv</option></select><button className="button primary" disabled={!discoveryConsent || !discoveryQuery.trim()}><Search size={16}/> Search</button><label className="provider-consent"><input type="checkbox" checked={discoveryConsent} onChange={(event) => setDiscoveryConsent(event.target.checked)}/> Send search terms to {discoveryProvider === 'crossref' ? 'Crossref' : 'arXiv'}.</label></form><div className="provider-note"><ShieldCheck size={16}/><span>Search terms are sent to the selected academic metadata provider. Results are provider records, not evidence of scientific validity.</span></div><p role="status" className="discovery-status">{discoveryStatus}</p><div className="publication-results">{discoveryResults.map((item, index) => <article className="publication" key={item.doi || item.id || index}><div className="publication-meta"><span>{item.year || 'Publication year unavailable'}</span><span>{item.provider || discoveryProvider}</span></div><h2>{item.title || 'Untitled provider record'}</h2><p>{item.authors || 'Author metadata unavailable'}</p>{item.abstract && <details><summary>Read abstract</summary><p>{item.abstract}</p></details>}<div className="publication-actions">{item.doi && <a href={`https://doi.org/${encodeURIComponent(item.doi)}`} target="_blank" rel="noopener noreferrer">Open DOI <ArrowRight size={13}/></a>}{item.pdf_url && <a href={item.pdf_url} target="_blank" rel="noopener noreferrer">Open public PDF <ArrowDownToLine size={13}/></a>}</div></article>)}</div></section>}

        {page === 'reproducibility' && <section className="analysis-page"><div className="page-intro compact"><div><p className="eyebrow">STRUCTURED STUDY INSPECTION</p><h1>Compare study reporting</h1><p>Compare source-reported methods and reporting signals across selected papers. Missing text is not proof that a method was absent.</p></div><button className="button primary" onClick={() => void compareStudies()} disabled={busy || !selectedComparison.length}><Table2 size={16}/> Compare {selectedComparison.length || ''} papers</button></div><div className="selection-table"><div className="table-heading"><span>Select papers</span><span>{selectedComparison.length} selected</span></div>{papers.map((paper) => <label className="selection-row" key={paper.id}><input type="checkbox" checked={selectedComparison.includes(paper.id)} onChange={(event) => setSelectedComparison((rows) => event.target.checked ? [...rows, paper.id] : rows.filter((id) => id !== paper.id))}/><FileText size={17}/><span><b>{paper.title || paper.filename}</b><small>{paper.authors || 'Authors unavailable'} · {paper.page_count} pages</small></span></label>)}</div>{comparison?.comparisons && <div className="comparison-results"><div className="section-heading"><div><p className="eyebrow">SOURCE-BASED MATRIX</p><h2>Reporting signals</h2></div><span className="candidate-badge">Rubric {comparison.rubric_version}</span></div><div className="comparison-scroll"><table className="comparison-table"><thead><tr><th>Criterion</th>{comparison.comparisons.map((entry: any) => <th key={entry.paper.id}>{entry.paper.title || 'Paper'}</th>)}</tr></thead><tbody>{comparison.comparisons[0]?.items.map((item: any, index: number) => <tr key={item.key || item.label}><th>{item.label}</th>{comparison.comparisons.map((entry: any) => { const signal = entry.items[index]; return <td key={entry.paper.id}><span className={`signal ${signal.state}`}>{signal.state === 'partially_reported' ? 'Signal found' : signal.state === 'not_found' ? 'Not found in sample' : 'Unverified'}</span>{signal.evidence && <details><summary>Inspect source · p. {signal.evidence.page}</summary><blockquote>{signal.evidence.quote}</blockquote></details>}</td>; })}</tr>)}</tbody></table></div></div>}</section>}

        {page === 'numbers' && <section className="analysis-page"><div className="page-intro compact"><div><p className="eyebrow">DETERMINISTIC SOURCE INSPECTION</p><h1>Numerical verification</h1><p>Inspect written number tokens in exact stored passages. This does not validate units, statistical meaning, or whether the result supports a claim.</p></div></div><div className="number-source-grid">{papers.map((paper) => <article className="source-study" key={paper.id}><div className="source-study-head"><span className="doc-icon"><FileText size={17}/></span><div><h2>{paper.title || paper.filename}</h2><small>{paper.page_count} pages</small></div></div><div className="passage-list">{citations.filter((citation) => citation.paper_id === paper.id).map((citation) => <button className="passage-button" key={citation.id} onClick={() => void inspectNumbers(citation)}><span>Page {citation.page}</span><q>{citation.quote}</q></button>)}</div><p className="note">Search evidence first to load exact passages for inspection.</p></article>)}</div></section>}

        {page === 'reports' && <section className="reports-page"><div className="page-intro compact"><div><p className="eyebrow">SAVED SOURCE QUERIES</p><h1>Evidence reports</h1><p>Save a question and its current matching passages to revisit. Reports use exact stored evidence and are not unrestricted AI-written manuscripts.</p></div></div><div className="report-create"><div><FileText size={19}/><span><b>Create an evidence report</b><small>Save the current evidence search for a question.</small></span></div><label className="report-query"><span className="sr-only">Report title</span><input value={reportTitle} onChange={(e) => setReportTitle(e.target.value)} placeholder="Report title" maxLength={100}/></label><label className="report-query"><span className="sr-only">Evidence question</span><input value={querySearch} onChange={(e) => setQuerySearch(e.target.value)} placeholder="Research question to save" maxLength={300}/></label><button className="button primary" disabled={!querySearch.trim() || !caps?.saved_reports} onClick={() => void createReport()}><Plus size={15}/> Save report</button></div>{reports.length ? <div className="report-list">{reports.map((report) => <article className="report-row" key={report.id}><div className="report-icon"><FileText size={18}/></div><div><h2>{report.title}</h2><p>{report.query}</p><small>{report.source_count} cited passages · {new Date(report.created_at).toLocaleDateString()}</small></div><div className="report-actions"><button className="button quiet" onClick={() => void exportSavedReport(report, 'md')}>Markdown</button><button className="button quiet" onClick={() => void exportSavedReport(report, 'json')}>JSON</button><button className="icon-button" aria-label={`Open report ${report.title}`} onClick={async () => { try { const result = await api<any>(`/api/cloud/workspaces/${workspace}/evidence-reports/${report.id}`); setCitations(result.evidence || []); setPage('assistant'); setAnswerState('Saved report evidence · no new inference was generated.'); } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not open report.'); } }}><ArrowRight size={16}/></button></div></article>)}</div> : <div className="library-empty small-empty"><FileText size={25}/><h2>No saved evidence reports yet</h2><p>Search evidence in the assistant, then save a source query here.</p><button className="text-link" onClick={() => go('assistant')}>Open research assistant <ArrowRight size={14}/></button></div>}</section>}

        {page === 'history' && <section className="history-page"><div className="page-intro compact"><div><p className="eyebrow">PERSISTENT WORKSPACE RECORD</p><h1>Research history</h1><p>Conversations are saved with their exact source links. Deleting source evidence also removes turns that cite it.</p></div><button className="button primary" onClick={newConversation}><Plus size={16}/> New conversation</button></div>{groupedTurns.length ? <div className="history-list">{groupedTurns.map((group) => <article className="history-item" key={group.id}><div className="history-icon"><MessageSquareText size={18}/></div><div className="history-main"><p className="eyebrow">{new Date(group.latest.created_at).toLocaleString()}</p><h2>{group.latest.question}</h2><p>{group.latest.answer || 'Evidence search · no generated answer saved'}</p><small>{group.items.reduce((sum, item) => sum + item.citation_ids.length, 0)} linked source references</small></div><div className="history-actions"><button className="button secondary" onClick={() => resumeConversation(group.latest)}>Open conversation</button><button className="icon-button danger" aria-label="Delete conversation" onClick={() => void deleteConversation(group.id)}><Trash2 size={16}/></button></div></article>)}</div> : <div className="library-empty small-empty"><History size={24}/><h2>Your research history will appear here</h2><p>Ask a question in the research assistant to save your first conversation.</p></div>}</section>}

        {page === 'engine' && <ScientificEngineStatus />}
        {page === 'settings' && <section className="settings-page"><div className="page-intro compact"><div><p className="eyebrow">PREFERENCES</p><h1>Workspace settings</h1><p>Manage this workspace and your secure session.</p></div></div><div className="settings-panel"><div className="setting-row"><span><b>Current workspace</b><small>{activeWorkspace?.title || 'No workspace selected'}</small></span><button className="button secondary" onClick={() => setCreateWorkspaceOpen(true)}>Create workspace</button></div><div className="setting-row"><span><b>Appearance</b><small>Saved as a preference for this workspace</small></span><button className="button secondary" onClick={() => void changeTheme()}>{dark ? <Sun size={15}/> : <Moon size={15}/>} Switch to {dark ? 'light' : 'dark'} theme</button></div><div className="setting-row"><span><b>External research processing</b><small>Gemini access: {caps?.gemini ? 'eligible for this signed-in session' : 'unavailable for this session'}. Each request still requires explicit consent.</small></span><ShieldCheck size={18}/></div><div className="setting-row"><span><b>Sign out</b><small>End this browser session and return to sign in.</small></span><button className="button secondary" onClick={() => void signOut()}><LogOut size={15}/> Sign out</button></div></div></section>}
      </div></div>
    </main>
    {createWorkspaceOpen && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setCreateWorkspaceOpen(false); }}><form className="workspace-create-dialog" role="dialog" aria-modal="true" aria-labelledby="workspace-create-title" onSubmit={(event) => void createWorkspace(event)}><div className="dialog-heading"><div><p className="eyebrow">PRIVATE RESEARCH SPACE</p><h2 id="workspace-create-title">Create a workspace</h2><p>Documents and research history stay scoped to this workspace.</p></div><button type="button" className="icon-button" aria-label="Close create workspace dialog" onClick={() => setCreateWorkspaceOpen(false)}><X/></button></div><label className="workspace-name-label">Workspace name<input autoFocus maxLength={100} value={newWorkspaceName} onChange={(event) => setNewWorkspaceName(event.target.value)} placeholder="e.g. Materials review" required/></label><div className="dialog-actions"><button type="button" className="button secondary" onClick={() => setCreateWorkspaceOpen(false)}>Cancel</button><button type="submit" className="button primary" disabled={!newWorkspaceName.trim()}>Create private workspace</button></div></form></div>}
    {uploadOpen && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setUploadOpen(false); }}><section className="upload-dialog" role="dialog" aria-modal="true" aria-labelledby="upload-title"><div className="dialog-heading"><div><p className="eyebrow">ADD TO PAPER LIBRARY</p><h2 id="upload-title">Upload research papers</h2><p>PDF files are processed privately in this workspace.</p></div><button className="icon-button" aria-label="Close upload dialog" onClick={() => setUploadOpen(false)}><X/></button></div><button className={`dropzone ${dragging ? 'dragging' : ''}`} onClick={() => fileInput.current?.click()} onDragOver={(event) => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); void processFiles([...event.dataTransfer.files]); }}><span className="dropzone-icon"><Upload size={21}/></span><b>Drop PDF papers here</b><span>or choose files from your computer</span><small>PDF · up to {formatBytes(maxBytes)} each · max {caps?.pdf_upload?.max_pages || 24} pages · up to 10 files per batch</small><span className="button secondary choose-files">Choose PDF files</span><input ref={fileInput} className="sr-only" type="file" accept="application/pdf,.pdf" multiple onChange={(event) => { if (event.target.files) void processFiles([...event.target.files]); event.target.value = ''; }}/></button><div className="quota-note"><ShieldCheck size={15}/><span>Uploads are validated by the confined document processor. Unsupported or oversized PDFs receive an actionable error.</span></div>{uploadTasks.length > 0 && <div className="dialog-queue">{uploadTasks.map((task) => <div key={task.id} className="dialog-queue-row"><FileText size={15}/><span>{task.name}</span><strong className={task.status}>{task.error || taskStatus(task.status)}</strong></div>)}</div>}<div className="dialog-actions"><button className="button secondary" onClick={() => setUploadOpen(false)}>Close</button><button className="button primary" onClick={() => setUploadOpen(false)}>Done</button></div></section></div>}
    {readerPaper && page !== 'library' && page !== 'assistant' && <div className="reader-modal"><ReaderPanel paper={readerPaper} page={readerPage} setPage={setReaderPage} citation={activeCitation} workspace={workspace} caps={caps} close={() => setReaderPaper(null)}/></div>}
    {commandOpen && <div className="modal-backdrop command-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setCommandOpen(false); }}><section className="command-dialog" role="dialog" aria-modal="true" aria-label="Navigate research workspace"><label className="command-search"><Command size={17}/><input autoFocus value={commandQuery} onChange={(event) => setCommandQuery(event.target.value)} placeholder="Jump to a workspace or tool…"/></label><div className="command-options">{papers.filter((paper) => `${paper.title || ''} ${paper.filename} ${paper.authors || ''}`.toLocaleLowerCase().includes(commandQuery.toLocaleLowerCase())).slice(0, 6).map((paper) => <button key={`paper-${paper.id}`} onClick={() => { openPaper(paper, setReaderPaper, setReaderPage, go); setCommandOpen(false); }}><FileText size={16}/><span className="command-paper-result"><b>{paper.title || paper.filename}</b><small>{paper.authors || 'Research paper'} · {paper.page_count} pages</small></span><ArrowRight size={14}/></button>)}{filteredCommands.map((item) => <button key={item.key} onClick={() => { go(item.key); setCommandOpen(false); }}><Icon>{item.icon}</Icon>{item.label}<ArrowRight size={14}/></button>)}</div><p><kbd>Esc</kbd> Close <span>·</span> <kbd>⌘ K</kbd> Open anytime</p></section></div>}
  </div>;
}

function ScientificEngineStatus() {
  const available = ['Private workspace and membership-scoped document library', 'Confined PDF ingestion and original-page preview', 'Workspace-scoped evidence retrieval with lexical, dense, hybrid, and adaptive routes', 'Consent-gated Gemini answers and external passage embeddings for eligible sessions', 'Crossref and arXiv discovery with explicit provider consent', 'Source-based study reporting comparison', 'Deterministic written-number inspection', 'Saved evidence queries with Markdown and JSON export'];
  const pending = ['Scientific claim extraction and review graph', 'Context-aware contradiction assessment', 'Research gaps and counterexample screening', 'Full reproducibility rubric and researcher review history', 'Typed scientific calculations and dependency invalidation', 'Multi-paper synthesis and conclusion stress testing', 'Experiment plans and systematic literature reviews', 'Durable scientific workflow orchestration', 'Versioned reports and all original export formats'];
  return <section className="engine-page"><div className="page-intro compact"><div><p className="eyebrow">IMPLEMENTATION TRANSPARENCY</p><h1>Scientific engine</h1><p>Hosted controls are shown only where authenticated workspace APIs support real operations. Local engine availability does not mean the feature is enabled in this cloud workspace.</p></div></div><div className="engine-status-grid"><section className="engine-status-card"><div className="engine-status-heading"><span className="status-dot ready"/><div><h2>Available in this cloud workspace</h2><p>Integrated with the current authenticated API surface.</p></div></div><ul>{available.map((item) => <li key={item}>{item}</li>)}</ul></section><section className="engine-status-card pending"><div className="engine-status-heading"><span className="status-dot pending"/><div><h2>Cloud integration still pending</h2><p>These original modules do not yet have workspace-isolated hosted APIs.</p></div></div><ul>{pending.map((item) => <li key={item}>{item}</li>)}</ul><a href="https://github.com/KevinKattakayam/Research-Paper-Navigator/blob/main/docs/HOSTED_RESEARCH_IMPLEMENTATION_MAP.md" target="_blank" rel="noopener noreferrer">Review the feature-to-cloud implementation map <ArrowRight size={14}/></a></section></div><p className="engine-honesty"><ShieldCheck size={16}/> No offline capability is presented here as a hosted feature without an authenticated cloud API.</p></section>;
}

function openPaper(paper: Paper, setPaper: (paper: Paper) => void, setPage: (page: number) => void, go: (key: PageKey) => void) { setPaper(paper); setPage(1); go('library'); }
function jobFor(paper: Paper, jobs: Job[]) { return jobs.find((job) => job.document === paper.document_id); }
function taskStatus(status: UploadTask['status']) { return ({ queued: 'Waiting to upload', uploading: 'Uploading bytes', processing: 'Queued for secure processing', ready: 'Ready for research', failed: 'Upload failed' } as const)[status]; }
function formatBytes(bytes: number) { return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(bytes % (1024 * 1024) ? 1 : 0)} MiB` : `${Math.ceil(bytes / 1024)} KiB`; }
function StatusBadge({ state }: { state: string }) { const text = state === 'ready' ? 'Ready' : state === 'failed' ? 'Needs attention' : state === 'processing' || state === 'queued' ? 'Processing' : 'Indexed'; return <span className={`status-badge ${state}`}>{['queued', 'processing'].includes(state) && <LoaderCircle size={12} className="spin"/>}{text}</span>; }
function PaperRow({ paper, open }: { paper: Paper; open: () => void; busyDelete: () => void }) { return <button className="recent-paper" onClick={open}><span className="doc-icon"><FileText size={18}/></span><span className="recent-paper-copy"><b>{paper.title || paper.filename}</b><small>{paper.authors || 'Research paper'} · {paper.page_count} pages</small></span><span className="recent-paper-date">{new Date(paper.created_at).toLocaleDateString()}</span><ChevronRight size={16}/></button>; }
function PaperCard({ paper, jobs, selected, toggle, open, ask, remove }: { paper: Paper; jobs: Job[]; selected: boolean; toggle: () => void; open: () => void; ask: () => void; remove: () => void }) { const job = jobFor(paper, jobs); return <article className="paper-card"><div className="paper-card-top"><label className="comparison-check" title="Select for study comparison"><input type="checkbox" checked={selected} onChange={toggle}/><span className="sr-only">Select {paper.title || paper.filename} for comparison</span></label><button className="icon-button" aria-label={`Delete ${paper.title || paper.filename}`} onClick={remove}><Trash2 size={16}/></button></div><button className="paper-art" onClick={open} aria-label={`Open ${paper.title || paper.filename}`}><span className="doc-cover"><FileText size={26}/><i/><i/><i/></span><span className="page-count">{paper.page_count} pages</span></button><div className="paper-card-info"><StatusBadge state={job?.state || 'ready'}/><h2><button onClick={open}>{paper.title || paper.filename}</button></h2><p>{paper.authors || 'Author metadata unavailable'}</p>{paper.doi && <small className="doi">DOI · {paper.doi}</small>}<div className="paper-card-actions"><button className="button secondary" onClick={open}><BookOpen size={14}/> Open paper</button><button className="button quiet" onClick={ask}><Sparkles size={14}/> Ask</button></div></div></article>; }
function ReaderPanel({ paper, page, setPage, citation, workspace, caps, close, compact = false }: { paper: Paper | null; page: number; setPage: (page: number) => void; citation: Citation | null; workspace: string; caps: Capabilities | null; close: () => void; compact?: boolean }) {
  const [zoom, setZoom] = useState(100);
  if (!paper?.document_id) return <div className="reader-unavailable"><p>Original page preview is unavailable for this record.</p><button className="icon-button" onClick={close} aria-label="Close reader"><X/></button></div>;
  const count = paper.page_count || caps?.pdf_upload?.max_pages || 24;
  const imageUrl = citation && citation.page === page ? `/api/cloud/workspaces/${workspace}/pdfs/${paper.document_id}/citations/${encodeURIComponent(citation.id)}/preview` : `/api/cloud/workspaces/${workspace}/pdfs/${paper.document_id}/pages/${page}/preview`;
  return <section className={`reader-panel ${compact ? 'compact-reader' : ''}`} aria-label={`PDF reader for ${paper.title || paper.filename}`}>
    <div className="reader-toolbar"><div className="reader-document"><FileText size={16}/><span>{paper.title || paper.filename}</span></div><div className="reader-controls"><button className="icon-button" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(Math.max(1, page - 1))}><ChevronLeft size={16}/></button><span>{page} / {count}</span><button className="icon-button" aria-label="Next page" disabled={page >= count} onClick={() => setPage(Math.min(count, page + 1))}><ChevronRight size={16}/></button><a className="icon-button" aria-label="Download original PDF" href={`/api/cloud/workspaces/${workspace}/pdfs/${paper.document_id}`}><ArrowDownToLine size={16}/></a><button className="icon-button reader-close" aria-label="Close PDF reader" onClick={close}><X size={16}/></button></div></div>
    <div className={`pdf-canvas zoom-level-${zoom}`}><img src={imageUrl} alt={`Page ${page} of ${paper.title || paper.filename}${citation?.page === page ? ', exact citation region highlighted' : ''}`} loading="lazy"/><div className="zoom-control"><button aria-label="Zoom out" disabled={zoom <= 80} onClick={() => setZoom((value) => Math.max(80, value - 10))}><ZoomOut size={15}/></button><span className="zoom-level">{zoom}%</span><button aria-label="Zoom in" disabled={zoom >= 125} onClick={() => setZoom((value) => Math.min(125, value + 10))}><ZoomIn size={15}/></button></div></div>
    {citation && <div className="reader-citation"><span>SELECTED CITATION · PAGE {citation.page}</span><q>{citation.quote}</q></div>}
  </section>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
