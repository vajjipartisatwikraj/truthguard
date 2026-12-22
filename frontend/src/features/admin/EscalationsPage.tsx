import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { Answer, Escalation } from '@/api/types';
import { ConflictComparison } from '@/domain/Sources';
import { EscalationCard } from '@/domain/Escalation';
import { Alert, Button, Dialog, EmptyState, ErrorState, Field, LoadingBlock, PageHeader, SegmentedControl, Stack, TextArea, TextField, useToast } from '@/ui';
import c from '../common.module.css';

type Filter = 'active' | 'resolved' | 'all';

export function EscalationsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const [filter, setFilter] = useState<Filter>('active');
  const [target, setTarget] = useState<{ e: Escalation; mode: 'resolve' | 'dismiss' } | null>(null);
  const [look, setLook] = useState<string | null>(null);

  const q = useQuery({ queryKey: ['escalations'], queryFn: () => api.get<{ items: Escalation[] }>('/api/escalations') });
  const act = useMutation({
    mutationFn: (v: { id: string; action: string; resolution_value?: string; note?: string }) => api.patch<Escalation>(`/api/escalations/${v.id}`, { action: v.action, resolution_value: v.resolution_value, note: v.note }),
    onSuccess: (_e, v) => { qc.invalidateQueries({ queryKey: ['escalations'] }); qc.invalidateQueries({ queryKey: ['dashboard'] }); toast(v.action === 'take' ? 'Taken for review.' : v.action === 'reopen' ? 'Reopened.' : 'Saved.'); setTarget(null); },
  });
  const items = (q.data?.items ?? []).filter((e) => filter === 'all' || (filter === 'active' ? ['open', 'in_review'].includes(e.state) : ['resolved', 'dismissed'].includes(e.state)));

  return (
    <>
      <PageHeader title="Escalations" description="Questions the rules could not settle, and answers people doubted. Your decision is recorded with the question and shown to the person who asked." />
      <Stack gap={4}>
        <SegmentedControl label="Show" value={filter} onChange={setFilter} options={[{ value: 'active', label: 'Needs a decision' }, { value: 'resolved', label: 'Decided' }, { value: 'all', label: 'All' }]} />
        {q.isLoading ? <LoadingBlock /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : items.length ? (
          <div className={c.cols2}>
            {items.map((e) => (
              <EscalationCard key={e.id} e={e} link={false} actions={
                <>
                  <Button size="sm" icon="eye" onClick={() => setLook(e.question_id)}>See the sources</Button>
                  {e.state === 'open' ? <Button size="sm" onClick={() => act.mutate({ id: e.id, action: 'take' })}>Take it</Button> : null}
                  {e.state === 'open' || e.state === 'in_review' ? <>
                    <Button size="sm" variant="primary" icon="check" onClick={() => setTarget({ e, mode: 'resolve' })}>Decide</Button>
                    <Button size="sm" variant="ghost" onClick={() => setTarget({ e, mode: 'dismiss' })}>Dismiss</Button>
                  </> : <Button size="sm" variant="ghost" onClick={() => act.mutate({ id: e.id, action: 'reopen' })}>Reopen</Button>}
                </>
              } />
            ))}
          </div>
        ) : <EmptyState icon="circle-check" title="Nothing here">{filter === 'active' ? 'No escalation needs a decision.' : 'No escalations in this view.'}</EmptyState>}
      </Stack>
      <DecideDialog target={target} onClose={() => setTarget(null)} busy={act.isPending} error={act.isError ? act.error.message : null}
        onSubmit={(v) => act.mutate({ id: target!.e.id, action: target!.mode, ...v })} />
      <SourcesDialog id={look} onClose={() => setLook(null)} />
    </>
  );
}

function DecideDialog({ target, onClose, onSubmit, busy, error }: { target: { e: Escalation; mode: 'resolve' | 'dismiss' } | null; onClose: () => void; onSubmit: (v: { resolution_value?: string; note?: string }) => void; busy: boolean; error: string | null }) {
  const [value, setValue] = useState('');
  const [note, setNote] = useState('');
  if (!target) return null;
  const resolve = target.mode === 'resolve';
  const ok = resolve ? (value.trim() || note.trim()) : note.trim();
  return (
    <Dialog open onClose={onClose} title={resolve ? 'Decide this escalation' : 'Dismiss this escalation'}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button variant="primary" loading={busy} disabled={!ok} onClick={() => onSubmit({ resolution_value: resolve ? value.trim() || undefined : undefined, note: note.trim() || undefined })}>{resolve ? 'Save decision' : 'Dismiss'}</Button></>}>
      <Stack gap={4}>
        <p>{target.e.question_text}</p>
        {resolve ? <Field label="Value that applies" optional hint="Leave empty to explain in the note instead."><TextField data-autofocus value={value} maxLength={200} onChange={(e) => setValue(e.target.value)} /></Field> : null}
        <Field label={resolve ? 'Note' : 'Why is it dismissed?'} optional={resolve}><TextArea data-autofocus={!resolve || undefined} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} /></Field>
        {error ? <Alert tone="danger">{error}</Alert> : null}
      </Stack>
    </Dialog>
  );
}

function SourcesDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ['question', id], queryFn: () => api.get<Answer>(`/api/questions/${id}`), enabled: !!id });
  return (
    <Dialog open={!!id} onClose={onClose} title="Sources behind the answer">
      {q.isLoading ? <LoadingBlock /> : q.data ? <Stack gap={3}><p>{q.data.reason}</p><ConflictComparison versions={q.data.sources} /></Stack> : null}
    </Dialog>
  );
}
