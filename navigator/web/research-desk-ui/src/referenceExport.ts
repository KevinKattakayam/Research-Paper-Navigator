type Source = { paper_id: string; page: number; section: string | null; quote: string };
type Paper = { id: string; title: string | null; filename: string; authors: string | null; doi: string | null; publication_year?: number | null };

const plain = (text: string) => text.replace(/[\r\n\t]+/g, ' ').replace(/[\\`*_[\]<>#|]/g, '\\$&');
const doiLink = (doi: string) => 'https://doi.org/' + doi.split('/').map(encodeURIComponent).join('/').replace(/[()]/g, (char) => char === '(' ? '%28' : '%29');

export function formatAnswerReferences(question: string, answer: string, sources: (Source | null)[], papers: Paper[]) {
  const byPaper = new Map(papers.map(paper => [paper.id, paper]));
  const body = answer.replace(/\[([1-9][0-9]?)\](?!\()/g, (marker, number) =>
    Number(number) <= sources.length ? `[Source ${number}](#reference-${number})` : marker);
  const references = sources.map((source, index) => {
    const heading = `### Reference ${index + 1}`;
    if (!source) return `${heading}\n\nSource no longer available in this workspace.`;
    const paper = byPaper.get(source.paper_id);
    const title = plain(paper?.title || paper?.filename || 'Untitled paper');
    const authors = paper?.authors ? plain(paper.authors) : 'Authors unavailable';
    const year = paper?.publication_year ?? 'year unavailable';
    const doi = paper?.doi && /^10\.[0-9]{4,9}\/\S+$/.test(paper.doi) ? paper.doi : null;
    return [heading, '', `${authors} (${year}). *${title}*. PDF page ${source.page}${source.section ? `, ${plain(source.section)}` : ''}.`,
      ...(doi ? ['', `[DOI ${plain(doi)}](<${doiLink(doi)}>)`] : []),
      '', `> ${plain(source.quote)}`].join('\n');
  });
  return [`# ${plain(question)}`, '', body, '', '## Source references', '', references.join('\n\n')].join('\n');
}

export type EvidenceFormat = 'md' | 'json' | 'html' | 'csv' | 'bib' | 'ris';
export const evidenceFormats: Record<EvidenceFormat, string> = {
  md: 'Markdown', json: 'JSON', html: 'HTML', csv: 'CSV', bib: 'BibTeX', ris: 'RIS',
};
const html = (text: string) => text.replace(/[&<>"']/g, char =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char] || char);
const csv = (value: string | number | null) => {
  const text = String(value ?? '');
  return '"' + (/^\s*[=+@-]|^[\t\r\n]/.test(text) ? "'" + text : text).replace(/"/g, '""') + '"';
};
const oneLine = (text: string) => text.replace(/[\r\n\t\u0000-\u001f]+/g, ' ').trim();
const bib = (text: string) => oneLine(text).replace(/[\\{}%#&_$~^]/g, char => ({
  '\\': '\\textbackslash{}', '~': '\\textasciitilde{}', '^': '\\textasciicircum{}',
})[char] ?? '\\' + char);

export function formatEvidenceReport(title: string, question: string, sources: Source[], papers: Paper[], format: EvidenceFormat) {
  const byPaper = new Map(papers.map(paper => [paper.id, paper]));
  const entries = sources.map((source, index) => {
    const paper = byPaper.get(source.paper_id);
    return { reference: index + 1, title: paper?.title ?? null, source_file: paper?.filename ?? null,
      authors: paper?.authors ?? null, year: paper?.publication_year ?? null,
      doi: paper?.doi && /^10\.[0-9]{4,9}\/\S+$/.test(paper.doi) ? paper.doi : null,
      page: source.page, section: source.section, passage: source.quote };
  });
  const scope = 'This report records retrieved evidence. Scientific support and consensus require independent review.';
  if (format === 'json') return { text: JSON.stringify({ title, question, scope, references: entries }, null, 2), mime: 'application/json' };
  if (format === 'md') return { text: formatAnswerReferences(title, `**Research question**\n\n${plain(question)}\n\n${scope}`, sources, papers), mime: 'text/markdown' };
  if (format === 'csv') return { text: ['Reference,Title,Source file,Authors,Year,DOI,PDF page,Section,Supporting passage',
    ...entries.map(entry => Object.values(entry).map(csv).join(','))].join('\r\n'), mime: 'text/csv' };
  if (format === 'html') return {
    text: `<!doctype html><html lang="en"><meta charset="utf-8"><title>${html(title)}</title><main><h1>${html(title)}</h1><p>${html(question)}</p><p>${scope}</p>${entries.map(entry =>
      `<article id="reference-${entry.reference}"><h2>${entry.reference}. ${html(entry.title ?? entry.source_file ?? 'Untitled paper')}</h2><p>${html(entry.authors ?? 'Authors unavailable')} · ${entry.year ?? 'year unavailable'} · PDF page ${entry.page}${entry.section ? ` · ${html(entry.section)}` : ''}</p>${entry.doi ? `<a href="${html(doiLink(entry.doi))}">${html(entry.doi)}</a>` : ''}<blockquote>${html(entry.passage)}</blockquote></article>`
    ).join('')}</main></html>`, mime: 'text/html',
  };
  // Bibliographic formats hold one record per paper. Source page details remain in the report formats.
  const boundary = new Set<string>();
  const bibliography = entries.filter((_, index) => {
    const key = sources[index].paper_id;
    if (boundary.has(key)) return false;
    boundary.add(key);
    return true;
  });
  if (format === 'bib') return { text: bibliography.map((entry, index) => {
    const fields = { title: entry.title ?? entry.source_file, author: entry.authors,
      year: entry.year?.toString(), doi: entry.doi };
    return `@misc{reference${index + 1},\n` + Object.entries(fields).filter(([, value]) => value)
      .map(([key, value]) => `  ${key} = {${bib(value!)}},`).join('\n') + '\n}';
  }).join('\n\n'), mime: 'application/x-bibtex' };
  return { text: bibliography.map(entry => {
    const fields = { TI: entry.title ?? entry.source_file, AU: entry.authors,
      PY: entry.year?.toString(), DO: entry.doi };
    return ['TY  - GEN', ...Object.entries(fields).filter(([, value]) => value)
      .map(([key, value]) => `${key}  - ${oneLine(value!)}`), 'ER  - '].join('\r\n');
  }).join('\r\n\r\n'), mime: 'application/x-research-info-systems' };
}
