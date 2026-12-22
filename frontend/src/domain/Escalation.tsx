import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import type { Escalation } from '@/api/types';
import { Badge, KeyValue, StatusBadge, type Tone } from '@/ui';
import { fmtDateTime } from '@/lib/format';
import s from './Escalation.module.css';

export const ESC_STATE: Record<Escalation['state'], { label: string; tone: Tone; icon: 'flag' | 'eye' | 'check' | 'minus' }> = {
  open: { label: 'Open', tone: 'warn', icon: 'flag' },
  in_review: { label: 'In review', tone: 'resolved', icon: 'eye' },
  resolved: { label: 'Resolved', tone: 'ok', icon: 'check' },
  dismissed: { label: 'Dismissed', tone: 'neutral', icon: 'minus' },
};

export function EscalationState({ state }: { state: Escalation['state'] }) {
  const m = ESC_STATE[state];
  return <Badge tone={m.tone} icon={m.icon}>{m.label}</Badge>;
}

/** One escalation: who raised it, why, and what was decided. `actions` holds the admin controls. */
export function EscalationCard({ e, actions, link }: { e: Escalation; actions?: ReactNode; link?: boolean }) {
  const rows = [
    { label: 'Raised', value: `${e.source === 'auto' ? 'Automatically, because the rules could not decide' : 'By the person who asked'} · ${fmtDateTime(e.created_at)}` },
    { label: 'Reason', value: e.reason },
    ...(e.assignee ? [{ label: 'Handled by', value: e.assignee }] : []),
    ...(e.resolution_value ? [{ label: 'Value that applies', value: <strong>{e.resolution_value}</strong> }] : []),
    ...(e.resolution_note ? [{ label: 'Note', value: e.resolution_note }] : []),
  ];
  return (
    <article className={s.card}>
      <header className={s.head}>
        <EscalationState state={e.state} />
        <span className={s.id}>{e.id}</span>
        {e.answer_status ? <StatusBadge status={e.answer_status} size="sm" /> : null}
      </header>
      {e.question_text ? (
        <p className={s.q}>{link ? <Link to={`/questions/${e.question_id}`}>{e.question_text}</Link> : e.question_text}</p>
      ) : null}
      <KeyValue items={rows} />
      {actions ? <div className={s.actions}>{actions}</div> : null}
    </article>
  );
}
