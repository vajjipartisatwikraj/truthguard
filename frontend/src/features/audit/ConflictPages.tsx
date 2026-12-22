import { useDeferredValue, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { RegisterList, RegisterRow, RuleDetail } from '@/api/types';
import { ConflictComparison } from '@/domain/Sources';
import { Checkbox, EmptyState, ErrorState, KeyValue, LinkButton, LoadingBlock, PageHeader, Pagination, Panel, Select, Stack, StatusBadge, Table, TextField, STATUS_META, type AnswerStatus, type Column } from '@/ui';
import { fmtDate, ruleLabel, ruleName } from '@/lib/format';
import c from '../common.module.css';

const LIMIT = 25;

export function ConflictsPage() {
  const nav = useNavigate();
  const [text, setText] = useState('');
  const search = useDeferredValue(text);
  const [status, setStatus] = useState('');
  const [onlyConflicts, setOnly] = useState(true);
  const [offset, setOffset] = useState(0);
  const q = useQuery({
    queryKey: ['register', search, status, onlyConflicts, offset],
    queryFn: () => api.get<RegisterList>('/api/register', { q: search, status, conflicts_only: onlyConflicts, limit: LIMIT, offset }),
    placeholderData: keepPreviousData,
  });
  const cols: Column<RegisterRow>[] = [
    { key: 'rule', header: 'Rule', cell: (r) => <><strong>{ruleName(r.topic, r.subject, r.region)}</strong><span className={c.sub}>{r.n_docs} documents · {r.n_values} different values</span></> },
    { key: 'st', header: 'Outcome', cell: (r) => <StatusBadge status={r.status} size="sm" /> },
    { key: 'val', header: 'Value that applies', cell: (r) => r.final_value ?? '—', hideBelow: 'sm' },
    { key: 'by', header: 'Decided by', cell: (r) => ruleLabel(r.decided_by), hideBelow: 'md' },
  ];
  return (
    <>
      <PageHeader title="Conflict register" description={`Every rule, resolved as of the reference date. ${onlyConflicts ? 'Showing rules where documents give different values.' : 'Showing all rules.'}`} />
      <Panel flush>
        <div className={c.toolbar}>
          <div className={c.grow}><TextField type="search" aria-label="Search rules" placeholder="Search by topic, subject or region" value={text} onChange={(e) => { setText(e.target.value); setOffset(0); }} /></div>
          <div><Select aria-label="Outcome" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
            <option value="">Any outcome</option>
            {(Object.keys(STATUS_META) as AnswerStatus[]).map((s) => <option key={s} value={s}>{STATUS_META[s].label}{q.data?.by_status[s] ? ` (${q.data.by_status[s]})` : ''}</option>)}
          </Select></div>
          <Checkbox label="Only differing values" checked={onlyConflicts} onChange={(v) => { setOnly(v); setOffset(0); }} />
        </div>
        {q.isLoading ? <LoadingBlock label="Resolving every rule" /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <>
            <Table caption="Rules" columns={cols} rows={q.data!.items} rowKey={(r) => r.rule_key} onRowClick={(r) => nav(`/conflicts/rule?key=${encodeURIComponent(r.rule_key)}`)}
              empty={<EmptyState icon="merge" title="No rules match">Change the filters to see more.</EmptyState>} />
            <Pagination total={q.data!.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Panel>
    </>
  );
}

export function RulePage() {
  const [params] = useSearchParams();
  const key = params.get('key') ?? '';
  const q = useQuery({ queryKey: ['rule', key], queryFn: () => api.get<RuleDetail>('/api/register/rule', { key }), enabled: !!key });
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError || !q.data) return <ErrorState error={q.error ?? new Error('No rule selected.')} />;
  const d = q.data;
  return (
    <>
      <PageHeader title={ruleName(d.topic, d.subject, d.region)} description={`Resolved as of ${fmtDate(d.as_of)}.`} actions={<LinkButton to="/conflicts" variant="ghost" icon="chevron-left">Conflict register</LinkButton>} />
      <Stack gap={6}>
        <Panel title="Outcome">
          <Stack gap={4}>
            <div><StatusBadge status={d.status} /></div>
            <KeyValue columns={2} items={[
              { label: 'Value that applies', value: <strong>{d.final_value ?? 'None'}</strong> },
              { label: 'Decided by', value: ruleLabel(d.rule_applied) },
              { label: 'Reason', value: d.reason },
            ]} />
            {d.resolution_steps.length ? <ol className={c.stackGap} style={{ paddingLeft: 'var(--s-5)', margin: 0 }}>{d.resolution_steps.map((s, i) => <li key={i}>{s}</li>)}</ol> : null}
          </Stack>
        </Panel>
        <Panel title="All versions" description="Ordered by effective date." flush>
          <ConflictComparison versions={d.versions} />
        </Panel>
      </Stack>
    </>
  );
}
