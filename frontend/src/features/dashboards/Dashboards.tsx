import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { Dashboard } from '@/api/types';
import { EscalationState } from '@/domain/Escalation';
import { Alert, Badge, BarList, EmptyState, ErrorState, FigureStrip, LinkButton, LoadingBlock, PageHeader, Panel, Stack, StatusBadge, STATUS_META, STATUS_ORDER, type AnswerStatus, type Tone } from '@/ui';
import { fmtDateTime, shortHash } from '@/lib/format';
import c from '../common.module.css';

const TONE_COLOR: Record<Tone, string> = { ok: 'var(--c-ok)', resolved: 'var(--c-resolved)', danger: 'var(--c-danger)', neutral: 'var(--c-text-3)', warn: 'var(--c-warn)' };

function statusBars(by: Record<string, number>) {
  return STATUS_ORDER.map((s) => ({ label: STATUS_META[s].label, value: by[s] ?? 0, tone: TONE_COLOR[STATUS_META[s].tone] }));
}

function useDashboard() {
  return useQuery({ queryKey: ['dashboard'], queryFn: () => api.get<Dashboard>('/api/dashboard') });
}

export function AdminDashboard() {
  const q = useDashboard();
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;
  const open = (d.escalations?.open ?? 0) + (d.escalations?.in_review ?? 0);
  return (
    <>
      <PageHeader title="Overview" description="The state of the document library and the work waiting for a person." actions={<LinkButton to="/documents" variant="primary" icon="upload">Add a document</LinkButton>} />
      <Stack gap={6}>
        <FigureStrip items={[
          { label: 'Documents', value: d.library.documents, note: `${d.library.rules} rules` },
          { label: 'Rules in conflict', value: d.register.with_conflict },
          { label: 'Unresolved conflicts', value: d.register.by_status.UNRESOLVED ?? 0, note: 'rules cannot decide' },
          { label: 'Open escalations', value: open },
          { label: 'Review queue', value: d.library.review_open, note: 'items to check' },
          { label: 'Trust rules', value: `v${d.trust.version}`, note: d.trust.policy.replace('_', ' ') },
        ]} />
        <div className={c.cols2}>
          <Panel title="Escalations waiting" actions={<Link to="/escalations">Open queue</Link>} flush>
            {d.open_escalations.length ? (
              <ul className={c.list} role="list">
                {d.open_escalations.map((e: any) => (
                  <li key={e.id}><div className={c.listRow}><span className={c.rowText}>{e.text}</span><EscalationState state={e.state} /></div></li>
                ))}
              </ul>
            ) : <EmptyState icon="check" title="Nothing is waiting">New escalations appear here.</EmptyState>}
          </Panel>
          <Panel title="Rules by outcome" description="Each rule resolved as of the reference date." actions={<Link to="/conflicts">Open register</Link>}>
            <BarList items={statusBars(d.register.by_status)} />
          </Panel>
        </div>
        <Panel title="Recent uploads" actions={<Link to="/documents">Documents</Link>} flush>
          {d.jobs.length ? (
            <ul className={c.list} role="list">
              {d.jobs.map((j: any) => (
                <li key={j.id}>
                  <div className={c.listRow}>
                    <span className={c.rowText}>{j.filename}<span className={c.sub}>{fmtDateTime(j.created_at)}</span></span>
                    <Badge tone={j.state === 'done' ? 'ok' : j.state === 'failed' ? 'danger' : 'resolved'} size="sm">{j.state}</Badge>
                  </div>
                </li>
              ))}
            </ul>
          ) : <EmptyState icon="upload" title="No uploads yet" action={<LinkButton to="/documents" size="sm">Add a document</LinkButton>}>Uploaded documents are read, indexed and checked for conflicts.</EmptyState>}
        </Panel>
      </Stack>
    </>
  );
}

export function AuditorDashboard() {
  const q = useDashboard();
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;
  return (
    <>
      <PageHeader title="Overview" description="Read-only view of conflicts, evidence and changes to the trust rules." />
      <Stack gap={6}>
        {d.chain.ok
          ? <Alert tone="ok" title="Audit chain verified">All {d.chain.entries} passport records link to the one before them.</Alert>
          : <Alert tone="danger" title="Audit chain is broken">Record {d.chain.first_bad_line} does not match its hash. Records after it cannot be trusted.</Alert>}
        <FigureStrip items={[
          { label: 'Passports', value: d.passports },
          { label: 'Rules in conflict', value: d.register.with_conflict, note: `of ${d.register.rules} rules` },
          { label: 'Unresolved', value: d.register.by_status.UNRESOLVED ?? 0 },
          { label: 'Trust rule changes', value: d.trust_changes },
          { label: 'Documents', value: d.library.documents },
        ]} />
        <div className={c.cols2}>
          <Panel title="Rules by outcome" actions={<Link to="/conflicts">Conflict register</Link>}>
            <BarList items={statusBars(d.register.by_status)} />
          </Panel>
          <Panel title="Latest passports" actions={<Link to="/passports">All passports</Link>} flush>
            {d.recent.length ? (
              <ul className={c.list} role="list">
                {d.recent.map((p: any) => (
                  <li key={p.hash}>
                    <Link to={`/passports/${p.hash}`} className={c.listRow} style={{ textDecoration: 'none', color: 'inherit' }}>
                      <span className={c.rowText}>{p.question}<span className={c.sub}>{shortHash(p.hash)} · {fmtDateTime(p.logged_at)}</span></span>
                      <StatusBadge status={p.status as AnswerStatus} size="sm" />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : <EmptyState icon="fingerprint" title="No passports yet">A passport is written for every answered question.</EmptyState>}
          </Panel>
        </div>
      </Stack>
    </>
  );
}
