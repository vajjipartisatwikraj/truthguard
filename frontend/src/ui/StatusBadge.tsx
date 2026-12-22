import { Icon, type IconName } from './Icon';
import s from './StatusBadge.module.css';

export type AnswerStatus = 'CONSISTENT' | 'CONFLICT_RESOLVED' | 'UNRESOLVED' | 'NOT_COVERED' | 'NEEDS_CLARIFICATION';
export type Tone = 'ok' | 'resolved' | 'danger' | 'neutral' | 'warn';

/** The five answer statuses. Colour is never the only signal: each has its own icon and a text label. */
export const STATUS_META: Record<AnswerStatus, { label: string; icon: IconName; tone: Tone; meaning: string }> = {
  CONSISTENT: { label: 'Consistent', icon: 'circle-check', tone: 'ok', meaning: 'All sources state the same value.' },
  CONFLICT_RESOLVED: { label: 'Conflict resolved', icon: 'merge', tone: 'resolved', meaning: 'Sources disagreed and the rules chose one.' },
  UNRESOLVED: { label: 'Unresolved', icon: 'alert', tone: 'danger', meaning: 'Sources disagree and the rules cannot choose. Escalated to a person.' },
  NOT_COVERED: { label: 'Not covered', icon: 'circle-slash', tone: 'neutral', meaning: 'No document covers this question.' },
  NEEDS_CLARIFICATION: { label: 'Needs clarification', icon: 'help', tone: 'warn', meaning: 'The answer depends on something the question did not say.' },
};

export const STATUS_ORDER: AnswerStatus[] = ['CONSISTENT', 'CONFLICT_RESOLVED', 'UNRESOLVED', 'NEEDS_CLARIFICATION', 'NOT_COVERED'];

export function StatusBadge({ status, size = 'md' }: { status: AnswerStatus | string; size?: 'sm' | 'md' }) {
  const m = STATUS_META[status as AnswerStatus];
  if (!m) return <Badge tone="neutral">{status}</Badge>;
  return (
    <span className={[s.badge, s[m.tone], s[size]].join(' ')}>
      <Icon name={m.icon} size={size === 'sm' ? 14 : 16} />
      {m.label}
    </span>
  );
}

/** Any other state label (escalation, job, document). Optional icon; same shape as StatusBadge. */
export function Badge({ tone = 'neutral', icon, children, size = 'md' }: { tone?: Tone; icon?: IconName; children: React.ReactNode; size?: 'sm' | 'md' }) {
  return (
    <span className={[s.badge, s[tone], s[size]].join(' ')}>
      {icon ? <Icon name={icon} size={size === 'sm' ? 14 : 16} /> : null}
      {children}
    </span>
  );
}
