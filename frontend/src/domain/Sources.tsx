import type { ReactNode } from 'react';
import type { RuleVersion, Source } from '@/api/types';
import { Badge, Disclosure, Table, Tag, type Column } from '@/ui';
import { docType, fmtDate } from '@/lib/format';
import s from './Sources.module.css';

type Brief = Pick<Source, 'doc_uid' | 'doc_id' | 'title' | 'doc_type' | 'clause_no' | 'text' | 'value' | 'authority' | 'effective_date' | 'expiry_date' | 'why' | 'doc_status'>;

/** One cited clause: where it comes from and what it says. */
export function SourceCitation({ source, outcome, label }: { source: Brief; outcome?: ReactNode; label?: string | null }) {
  return (
    <article className={s.cite}>
      <header className={s.citeHead}>
        {label ? <span className={s.label}>{label}</span> : null}
        <span className={s.docId}>{source.doc_id ?? 'No document id'}</span>
        <Tag>{docType(source.doc_type)}</Tag>
        {source.clause_no ? <span className={s.meta}>clause {source.clause_no}</span> : null}
        {outcome ? <span className={s.outcome}>{outcome}</span> : null}
      </header>
      <p className={s.title}>{source.title}</p>
      <blockquote className={s.quote}>{source.text}</blockquote>
      <p className={s.meta}>
        Authority level {source.authority ?? 'unknown'} · effective {fmtDate(source.effective_date)}
        {source.expiry_date ? ` · expires ${fmtDate(source.expiry_date)}` : ''}
        {source.doc_status === 'DRAFT' ? ' · draft' : ''}
      </p>
    </article>
  );
}

/** Every version of a rule side by side, and what the Resolver did with each. */
export function ConflictComparison({ versions, caption = 'Versions of this rule' }: { versions: (RuleVersion | (Source & { applies?: boolean }))[]; caption?: string }) {
  const rows = versions.map((v) => ({ ...v, applies: 'applies' in v && v.applies !== undefined ? v.applies : (v as Source).used }));
  const cols: Column<(typeof rows)[number]>[] = [
    { key: 'doc', header: 'Document', cell: (v) => (<><span className={s.docId}>{v.doc_id ?? 'No id'}</span><span className={s.sub}>{docType(v.doc_type)}{v.clause_no ? ` · clause ${v.clause_no}` : ''}</span></>) },
    { key: 'value', header: 'Says', cell: (v) => <strong className={s.value}>{v.value ?? '—'}</strong> },
    { key: 'auth', header: 'Authority', cell: (v) => v.authority ?? 'unknown', hideBelow: 'sm' },
    { key: 'eff', header: 'Effective', cell: (v) => (<>{fmtDate(v.effective_date)}{v.expiry_date ? <span className={s.sub}>to {fmtDate(v.expiry_date)}</span> : null}</>), hideBelow: 'sm' },
    { key: 'out', header: 'Outcome', cell: (v) => (v.applies ? <Badge tone="ok" icon="check" size="sm">Applies</Badge> : <span className={s.why}><Badge tone="neutral" icon="minus" size="sm">Not used</Badge><span className={s.sub}>{v.why}</span></span>) },
  ];
  return <Table caption={caption} columns={cols} rows={rows} rowKey={(v) => v.chunk_id} />;
}

/** Collapsible list of citations (used for "not used" sources). */
export function CitationList({ title, sources }: { title: string; sources: Source[] }) {
  if (!sources.length) return null;
  return (
    <Disclosure summary={`${title} (${sources.length})`}>
      <div className={s.list}>
        {sources.map((c) => <SourceCitation key={c.chunk_id} source={c} label={c.label} outcome={<Badge tone="neutral" size="sm">{c.why}</Badge>} />)}
      </div>
    </Disclosure>
  );
}
