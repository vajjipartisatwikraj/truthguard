import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { ReviewItem } from '@/api/types';
import { Badge, Button, EmptyState, ErrorState, LoadingBlock, PageHeader, Panel, SegmentedControl, Table, useToast, type Column } from '@/ui';
import { fmtDateTime } from '@/lib/format';
import c from '../common.module.css';

const REASON: Record<string, string> = {
  low_ocr_confidence: 'Scan is hard to read', missing_effective_date: 'No effective date found', possible_prompt_injection: 'Text tries to instruct an AI',
  supersession_cycle: 'Two documents replace each other', unknown_doc_type: 'Document type unknown', unknown_authority: 'Authority unknown',
  no_content: 'No text found', ingest_error: 'Could not be read',
};
const ADVICE: Record<string, string> = {
  low_ocr_confidence: 'Open the original and check the values were read correctly.', missing_effective_date: 'Add the effective date to the document, or answers about it cannot be ordered by date.',
  possible_prompt_injection: 'Check the document is genuine. The instructions are ignored by the system.', supersession_cycle: 'Decide which document is current and correct the links.',
};

export function ReviewQueuePage() {
  const qc = useQueryClient();
  const toast = useToast();
  const [state, setState] = useState<'open' | 'reviewed'>('open');
  const q = useQuery({ queryKey: ['review', state], queryFn: () => api.get<{ items: ReviewItem[] }>('/api/review-queue', { state }) });
  const mark = useMutation({
    mutationFn: (id: number) => api.post(`/api/review-queue/${id}/reviewed`, {}),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['review'] }); qc.invalidateQueries({ queryKey: ['dashboard'] }); toast('Marked as reviewed.'); },
  });
  const cols: Column<ReviewItem>[] = [
    { key: 'why', header: 'Issue', cell: (r) => <><strong>{REASON[r.reason] ?? r.reason.replace(/_/g, ' ')}</strong><span className={c.sub}>{ADVICE[r.reason] ?? r.detail}</span></> },
    { key: 'doc', header: 'Document', cell: (r) => (r.doc_uid ? <Link to={`/documents/${r.doc_uid}`}>{r.doc_id ?? r.title ?? r.doc_uid}</Link> : '—') },
    { key: 'ts', header: 'Found', cell: (r) => fmtDateTime(r.ts), hideBelow: 'md' },
    { key: 'act', header: '', align: 'right', cell: (r) => (r.state === 'open'
      ? <Button size="sm" icon="check" loading={mark.isPending && mark.variables === r.id} onClick={() => mark.mutate(r.id)}>Mark reviewed</Button>
      : <Badge tone="ok" size="sm">Reviewed by {r.acted_by}</Badge>) },
  ];
  return (
    <>
      <PageHeader title="Review queue" description="Documents the system could not read or place with confidence. Marking an item reviewed records that a person looked at it; it does not change the document." />
      <Panel flush>
        <div className={c.toolbar}><SegmentedControl label="Show" value={state} onChange={setState} options={[{ value: 'open', label: 'Open' }, { value: 'reviewed', label: 'Reviewed' }]} /></div>
        {q.isLoading ? <LoadingBlock /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <Table caption="Review items" columns={cols} rows={q.data!.items} rowKey={(r) => String(r.id)} empty={<EmptyState icon="circle-check" title={state === 'open' ? 'The queue is empty' : 'Nothing reviewed yet'} />} />
        )}
      </Panel>
    </>
  );
}
