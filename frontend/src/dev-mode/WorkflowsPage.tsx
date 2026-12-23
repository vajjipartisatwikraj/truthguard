import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { Badge, EmptyState, ErrorState, LinkButton, LoadingBlock, PageHeader, Panel, SegmentedControl, StatusBadge, STATUS_META, Tag, type AnswerStatus, type Tone } from '@/ui';
import { fmtDateTime, fmtMs } from '@/lib/format';
import { KINDS, KIND_LABEL, type Kind, type Run } from './types';
import s from './dev.module.css';

const STATUS: Record<Run['status'], { tone: Tone; label: string }> = { ok: { tone: 'ok', label: 'Completed' }, warn: { tone: 'warn', label: 'Attention' }, fail: { tone: 'danger', label: 'Failed' } };

/** A question shows its answer status; every other kind shows whether the work completed. */
function Outcome({ r }: { r: Run }) {
  const st = r.summary?.status as string | undefined;
  if (r.kind === 'ask' && st && STATUS_META[st as AnswerStatus]) return <StatusBadge status={st} size="sm" />;
  return <Badge tone={STATUS[r.status].tone} size="sm">{STATUS[r.status].label}</Badge>;
}

export function WorkflowsPage() {
  const [kind, setKind] = useState<'' | Kind>('');
  const q = useQuery({
    queryKey: ['dev-runs', kind], queryFn: () => api.get<{ items: Run[]; counts: Record<string, number> }>('/api/dev/workflows', { kind, limit: 60 }),
    refetchInterval: 5000,
  });
  const counts = q.data?.counts ?? {};
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return (
    <>
      <PageHeader
        title="Recent workflows"
        description="Every question, document upload, deletion, escalation and rule change leaves a trace. Open one to replay it stage by stage."
        actions={<LinkButton to="/dev/sample" icon="play">Sample run</LinkButton>}
      />
      <Panel flush>
        <div className={s.filterBar}>
          <SegmentedControl label="Kind of workflow" value={kind} onChange={setKind} options={[
            { value: '', label: 'All', count: total }, ...KINDS.map((k) => ({ value: k, label: KIND_LABEL[k], count: counts[k] ?? 0 })),
          ]} />
        </div>
        {q.isLoading ? <LoadingBlock /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : q.data!.items.length ? (
          <ul className={s.runList} role="list">
            {q.data!.items.map((r) => (
              <li key={r.id}>
                <Link to={`/dev/workflows/${r.id}`} className={s.runRow}>
                  <span className={s.kind}><Tag tone="accent">{KIND_LABEL[r.kind] ?? r.kind}</Tag></span>
                  <span className={s.runTitle}>
                    {r.title}
                    {r.kind === 'ask' && r.summary?.value ? <span className={s.runValue}>{String(r.summary.value)}</span> : null}
                  </span>
                  <Outcome r={r} />
                  <span className={`${s.runMeta} ${s.hideSm}`}>{r.step_count} steps · {fmtMs(r.total_ms)} · {fmtDateTime(r.updated_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState icon="activity" title={kind ? `No ${KIND_LABEL[kind].toLowerCase()} workflows yet` : 'No workflows recorded yet'}>
            Ask a question or add a document while Dev Mode is on, and it appears here. Until then, <Link to="/dev/sample">replay the sample run</Link>.
          </EmptyState>
        )}
      </Panel>
    </>
  );
}
