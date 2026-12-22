import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { Answer, Dashboard } from '@/api/types';
import { AnswerCard } from '@/domain/AnswerCard';
import { Alert, Button, Field, LoadingBlock, PageHeader, Panel, Skeleton, Stack, StatusBadge, TextArea, useToast } from '@/ui';
import { fmtDateTime } from '@/lib/format';
import { useAuth } from '@/auth/AuthProvider';
import s from './AskPage.module.css';

const EXAMPLES = [
  'How much notice do Data staff at Headquarters have to give before they quit?',
  'What is the hotel expense cap per night for Finance staff at regional offices?',
  'How much is the daily food allowance for Sales staff at Headquarters currently?',
  'How much time do I have to ask for money back on First Class fares on domestic routes?',
  'What deposit is needed for group bookings on Economy Saver fares on international routes?',
  'What was the deadline to ask for a refund for Student fares on domestic routes on 18 June 2019?',
];

export function AskPage() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [text, setText] = useState('');
  const [qid, setQid] = useState<string | null>(null);

  const ask = useMutation({
    mutationFn: (v: { question: string; region?: string; subject?: string }) => api.post<Answer>('/api/questions', v),
    onSuccess: (a) => { qc.setQueryData(['question', a.id], a); setQid(a.id); qc.invalidateQueries({ queryKey: ['dashboard'] }); },
  });
  const answer = useQuery({ queryKey: ['question', qid], queryFn: () => api.get<Answer>(`/api/questions/${qid}`), enabled: !!qid });
  const recent = useQuery({ queryKey: ['dashboard'], queryFn: () => api.get<Dashboard>('/api/dashboard') });

  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim().length >= 3) ask.mutate({ question: text.trim() }); };
  const escalate = async (reason: string) => {
    await api.post(`/api/questions/${qid}/escalate`, { reason });
    await qc.invalidateQueries({ queryKey: ['question', qid] });
    toast('Sent to a knowledge admin.');
  };

  return (
    <>
      <PageHeader
        title={me?.role === 'admin' ? 'Try a question' : 'Ask a policy question'}
        description="Ask in your own words. Name the staff group, product or region, and add a date if you need the answer for a past day."
      />
      <Stack gap={6}>
        <Panel>
          <form onSubmit={submit} className={s.form}>
            <Field label="Your question" hint="Up to 500 characters.">
              <TextArea value={text} onChange={(e) => setText(e.target.value)} maxLength={500} rows={3} placeholder="For example: How much notice do Data staff at Headquarters have to give before they quit?" />
            </Field>
            <div className={s.row}>
              <Button type="submit" variant="primary" icon="search" loading={ask.isPending} disabled={text.trim().length < 3}>Ask</Button>
              {ask.isPending ? <span className={s.wait}>Checking the documents…</span> : null}
            </div>
          </form>
          <div className={s.examples}>
            <p className={s.exLabel}>Examples from the synthetic corpus</p>
            <ul className={s.exList} role="list">
              {EXAMPLES.map((x) => <li key={x}><button type="button" className={s.ex} onClick={() => setText(x)}>{x}</button></li>)}
            </ul>
          </div>
        </Panel>

        {ask.isError ? <Alert tone="danger" title="The question could not be answered">{ask.error.message}</Alert> : null}
        {ask.isPending ? <Panel><Skeleton lines={5} /></Panel> : null}
        {!ask.isPending && qid && answer.isLoading ? <LoadingBlock label="Loading the answer" /> : null}
        {!ask.isPending && answer.data ? (
          <AnswerCard
            answer={answer.data}
            onClarify={(c) => ask.mutate({ question: answer.data!.asked ?? answer.data!.text, [c.field]: c.value })}
            onEscalate={me?.role === 'end_user' ? escalate : undefined}
            showPassportLink={me?.role === 'admin'}
          />
        ) : null}

        {!qid && recent.data?.recent?.length ? (
          <Panel title="Your recent questions" actions={<Link to="/questions">See all</Link>} flush>
            <ul className={s.recent} role="list">
              {(recent.data.recent as { id: string; text: string; status: string; created_at: string }[]).map((r) => (
                <li key={r.id}>
                  <Link to={`/questions/${r.id}`} className={s.recentRow}>
                    <span className={s.recentText}>{r.text}</span>
                    <StatusBadge status={r.status} size="sm" />
                    <time className={s.when}>{fmtDateTime(r.created_at)}</time>
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        ) : null}
      </Stack>
    </>
  );
}
