import { useDeferredValue, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { Chain, Page, PassportRow } from '@/api/types';
import { PassportViewer } from '@/domain/PassportViewer';
import { Alert, Badge, EmptyState, ErrorState, LinkButton, LoadingBlock, PageHeader, Pagination, Panel, Select, StatusBadge, Table, TextField, STATUS_META, type AnswerStatus, type Column } from '@/ui';
import { fmtDateTime, shortHash } from '@/lib/format';
import c from '../common.module.css';

const LIMIT = 25;

export function PassportsPage() {
  const nav = useNavigate();
  const [text, setText] = useState('');
  const search = useDeferredValue(text);
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const chain = useQuery({ queryKey: ['chain'], queryFn: () => api.get<Chain>('/api/passports/verify') });
  const q = useQuery({
    queryKey: ['passports', search, status, offset],
    queryFn: () => api.get<Page<PassportRow>>('/api/passports', { q: search, status, limit: LIMIT, offset }),
    placeholderData: keepPreviousData,
  });
  const cols: Column<PassportRow>[] = [
    { key: 'q', header: 'Question', cell: (p) => <><strong>{p.question}</strong><span className={c.sub}>{shortHash(p.hash)} · {fmtDateTime(p.logged_at)}</span></> },
    { key: 'st', header: 'Outcome', cell: (p) => <StatusBadge status={p.status} size="sm" /> },
    { key: 'v', header: 'Value', cell: (p) => p.final_value ?? '—', hideBelow: 'sm' },
    { key: 'tc', header: 'Trust rules', cell: (p) => (p.trust_config_version ? `v${p.trust_config_version}` : '—'), hideBelow: 'md' },
  ];
  return (
    <>
      <PageHeader title="Evidence passports" description="One sealed record for every answer: the question, the sources, the decision and the rules in force at the time." />
      <div className={c.stackGap}>
        {chain.data ? (chain.data.ok
          ? <Alert tone="ok" title="Audit chain verified">{chain.data.entries} records, each linked to the one before by SHA-256.</Alert>
          : <Alert tone="danger" title="Audit chain is broken">Record {chain.data.first_bad_line} does not match its hash.</Alert>) : null}
        <Panel flush>
          <div className={c.toolbar}>
            <div className={c.grow}><TextField type="search" aria-label="Search questions" placeholder="Search questions" value={text} onChange={(e) => { setText(e.target.value); setOffset(0); }} /></div>
            <div><Select aria-label="Outcome" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
              <option value="">Any outcome</option>
              {(Object.keys(STATUS_META) as AnswerStatus[]).map((s) => <option key={s} value={s}>{STATUS_META[s].label}</option>)}
            </Select></div>
          </div>
          {q.isLoading ? <LoadingBlock /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
            <>
              <Table caption="Passports" columns={cols} rows={q.data!.items} rowKey={(p) => p.hash} onRowClick={(p) => nav(`/passports/${p.hash}`)}
                empty={<EmptyState icon="fingerprint" title="No passports yet">A passport is written each time a question is answered.</EmptyState>} />
              <Pagination total={q.data!.total} limit={LIMIT} offset={offset} onChange={setOffset} />
            </>
          )}
        </Panel>
      </div>
    </>
  );
}

export function PassportPage() {
  const { hash } = useParams();
  const q = useQuery({ queryKey: ['passport', hash], queryFn: () => api.get<Record<string, any>>(`/api/passports/${hash}`) });
  return (
    <>
      <PageHeader title="Passport" description={hash ? `Hash ${shortHash(hash, 16)}` : undefined} actions={<LinkButton to="/passports" variant="ghost" icon="chevron-left">All passports</LinkButton>} />
      {q.isLoading ? <LoadingBlock /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : <PassportViewer passport={q.data!} />}
      {q.data?.answer?.escalated ? <p style={{ marginTop: 'var(--s-4)' }}><Badge tone="danger" icon="flag">Escalated to a person</Badge></p> : null}
    </>
  );
}
