import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { DocDetail, DocLink } from '@/api/types';
import { useAuth } from '@/auth/AuthProvider';
import { Alert, Badge, Button, Dialog, EmptyState, ErrorState, KeyValue, LinkButton, LoadingBlock, PageHeader, Panel, Stack, Table, Tag, type Column } from '@/ui';
import { docType, fmtDate } from '@/lib/format';
import c from '../common.module.css';

const LINK_TEXT: Record<string, string> = { replaces: 'replaces', amends: 'amends', withdraws: 'withdraws', temporarily_overrides: 'temporarily overrides', inferred_next_version: 'is probably followed by' };

export function DocumentPage() {
  const { uid } = useParams();
  const { me } = useAuth();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [confirmOpen, setConfirmOpen] = useState(false);

  const q = useQuery({ queryKey: ['document', uid], queryFn: () => api.get<DocDetail>(`/api/documents/${uid}`) });

  const del = useMutation({
    mutationFn: () => api.delete(`/api/documents/${uid}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['documents'] });
      qc.invalidateQueries({ queryKey: ['dashboard'] });
      nav('/documents');
    },
  });

  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data!;

  const cols: Column<DocDetail['clauses'][number]>[] = [
    { key: 'no', header: 'Clause', cell: (x) => x.clause_no ?? '—', width: '5rem' },
    { key: 'text', header: 'Text', cell: (x) => <>{x.text}{x.region ? <Tag>{x.region}</Tag> : null}</> },
    { key: 'val', header: 'Value', cell: (x) => <strong>{x.value_text ?? '—'}</strong>, hideBelow: 'sm' },
  ];

  const linkRow = (l: DocLink, dir: 'out' | 'in') => (
    <li key={l.uid + l.type + dir} className={c.listRow}>
      <span className={c.rowText}>
        {dir === 'out' ? <>This document {LINK_TEXT[l.type] ?? l.type} </> : <>{docType(l.doc_type)} </>}
        <Link to={`/documents/${l.uid}`}>{l.doc_id ?? l.title}</Link>
        {dir === 'in' ? <> {LINK_TEXT[l.type] ?? l.type} this document</> : null}
      </span>
      <Badge size="sm" tone={l.explicit ? 'resolved' : 'neutral'}>{l.explicit ? 'stated in text' : 'inferred'}</Badge>
    </li>
  );

  const actions = (
    <>
      <LinkButton to="/documents" variant="ghost" icon="chevron-left">All documents</LinkButton>
      {me?.role === 'admin' && (
        <Button variant="danger" icon="circle-x" onClick={() => setConfirmOpen(true)}>Delete</Button>
      )}
    </>
  );

  return (
    <>
      <PageHeader title={d.doc_id ?? 'Document'} description={d.title} actions={actions} />
      <Stack gap={6}>
        {d.injection_flag ? <Alert tone="warn" title="Contains instructions aimed at an AI">The text includes sentences that try to steer a language model. They are stored as ordinary text and never followed.</Alert> : null}
        {d.near_dup_of ? <Alert tone="info">This file has the same content as <Link to={`/documents/${d.near_dup_of}`}>another document</Link> and is not indexed twice.</Alert> : null}
        <Panel title="Details">
          <KeyValue columns={2} items={[
            { label: 'Type', value: docType(d.doc_type) },
            { label: 'Authority level', value: d.authority ?? 'unknown' },
            { label: 'Status', value: d.status === 'DRAFT' ? <Badge tone="warn" size="sm">Draft</Badge> : <Badge tone="ok" size="sm">Approved</Badge> },
            { label: 'Version', value: d.version ?? 'unknown' },
            { label: 'Issued', value: fmtDate(d.issue_date) },
            { label: 'Effective', value: fmtDate(d.effective_date) },
            { label: 'Expires', value: d.expiry_date ? fmtDate(d.expiry_date) : 'no expiry' },
            { label: 'Read as', value: `${d.fmt.toUpperCase()} · ${d.parse_method} · ${d.n_pages} page${d.n_pages === 1 ? '' : 's'}` },
          ]} />
        </Panel>
        <Panel title="Clauses" description="Each clause that states a rule value." flush>
          <Table caption="Clauses" columns={cols} rows={d.clauses} rowKey={(x) => x.chunk_id} empty={<EmptyState icon="file-text" title="No rule clauses found">The text has no numbered clause that states a value.</EmptyState>} />
        </Panel>
        <div className={c.cols2}>
          <Panel title="Links to other documents" flush>
            {d.links_out.length || d.links_in.length ? <ul className={c.list} role="list">{d.links_out.map((l) => linkRow(l, 'out'))}{d.links_in.map((l) => linkRow(l, 'in'))}</ul>
              : <EmptyState icon="link" title="No links">This document does not replace, amend or withdraw another, and none does so to it.</EmptyState>}
          </Panel>
          <Panel title="Review items" flush>
            {d.review.length ? <ul className={c.list} role="list">{d.review.map((r) => <li key={r.id} className={c.listRow}><span className={c.rowText}>{r.reason.replace(/_/g, ' ')}<span className={c.sub}>{r.detail}</span></span></li>)}</ul>
              : <EmptyState icon="circle-check" title="Nothing to review" />}
          </Panel>
        </div>
      </Stack>

      <Dialog
        open={confirmOpen}
        onClose={() => { setConfirmOpen(false); del.reset(); }}
        title="Delete this document?"
        footer={
          <>
            <Button variant="ghost" onClick={() => { setConfirmOpen(false); del.reset(); }} disabled={del.isPending}>Cancel</Button>
            <Button variant="danger" loading={del.isPending} onClick={() => del.mutate()}>Delete permanently</Button>
          </>
        }
      >
        <Stack gap={4}>
          <p>
            This removes <strong>{d.doc_id ?? 'this document'}</strong> and all data made from it: its clauses, rules, search vectors, links and review items.
            Answers already given are not changed. This cannot be undone.
          </p>
          {del.isError && (
            <Alert tone="danger" title="Could not delete">{del.error instanceof Error ? del.error.message : 'An error occurred.'}</Alert>
          )}
        </Stack>
      </Dialog>
    </>
  );
}
