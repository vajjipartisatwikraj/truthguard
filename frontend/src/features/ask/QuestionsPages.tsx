import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { Answer, Page, QuestionRow } from '@/api/types';
import { AnswerCard } from '@/domain/AnswerCard';
import { EmptyState, ErrorState, LinkButton, LoadingBlock, PageHeader, Pagination, Panel, SegmentedControl, StatusBadge, Table, STATUS_META, useToast, type Column } from '@/ui';
import { fmtDateTime } from '@/lib/format';
import { useAuth } from '@/auth/AuthProvider';

const LIMIT = 15;

export function QuestionsPage() {
  const nav = useNavigate();
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const q = useQuery({ queryKey: ['questions', status, offset], queryFn: () => api.get<Page<QuestionRow>>('/api/questions', { status, limit: LIMIT, offset }) });
  const cols: Column<QuestionRow>[] = [
    { key: 'q', header: 'Question', cell: (r) => <Link to={`/questions/${r.id}`}>{r.text}</Link> },
    { key: 's', header: 'Status', cell: (r) => <StatusBadge status={r.status} size="sm" /> },
    { key: 'v', header: 'Answer', cell: (r) => r.final_value ?? '—', hideBelow: 'sm' },
    { key: 't', header: 'Asked', cell: (r) => fmtDateTime(r.created_at), hideBelow: 'md' },
  ];
  return (
    <>
      <PageHeader title="My questions" description="Everything you asked, with the status each answer ended in." actions={<LinkButton to="/" variant="primary" icon="search">Ask a question</LinkButton>} />
      <Panel flush actions={undefined}>
        <div style={{ padding: 'var(--s-4)' }}>
          <SegmentedControl
            label="Filter by status" value={status as string} onChange={(v) => { setStatus(v); setOffset(0); }}
            options={[{ value: '', label: 'All' }, ...Object.entries(STATUS_META).map(([k, m]) => ({ value: k, label: m.label }))]}
          />
        </div>
        {q.isLoading ? <LoadingBlock /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
          <>
            <Table caption="Questions" columns={cols} rows={q.data!.items} rowKey={(r) => r.id} onRowClick={(r) => nav(`/questions/${r.id}`)}
              empty={<EmptyState icon="search" title="No questions yet" action={<LinkButton to="/" variant="primary">Ask your first question</LinkButton>}>Questions you ask appear here with their sources.</EmptyState>} />
            <Pagination total={q.data!.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Panel>
    </>
  );
}

export function QuestionPage() {
  const { id } = useParams();
  const { me } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ['question', id], queryFn: () => api.get<Answer>(`/api/questions/${id}`) });
  const escalate = async (reason: string) => {
    await api.post(`/api/questions/${id}/escalate`, { reason });
    await qc.invalidateQueries({ queryKey: ['question', id] });
    toast('Sent to a knowledge admin.');
  };
  return (
    <>
      <PageHeader title="Answer" description={q.data ? `Asked ${fmtDateTime(q.data.asked_at)}` : undefined} actions={<LinkButton to="/questions" icon="chevron-left" variant="ghost">All questions</LinkButton>} />
      {q.isLoading ? <LoadingBlock /> : q.isError ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : (
        <AnswerCard
          answer={q.data!} showPassportLink={me?.role === 'admin'}
          onEscalate={me?.role === 'end_user' ? escalate : undefined}
          onClarify={(c) => api.post<Answer>('/api/questions', { question: q.data!.asked ?? q.data!.text, [c.field]: c.value }).then((a) => nav(`/questions/${a.id}`))}
        />
      )}
    </>
  );
}
