import type { Answer, Claim } from '@/api/types';
import { Alert, Badge, Disclosure, Stack, type Tone } from '@/ui';
import s from './Verification.module.css';

const VERDICT: Record<Claim['verdict'], { label: string; tone: Tone; icon: 'check' | 'x' | 'clock' | 'alert' }> = {
  SUPPORTED: { label: 'Supported', tone: 'ok', icon: 'check' },
  UNSUPPORTED: { label: 'Not supported', tone: 'danger', icon: 'x' },
  STALE: { label: 'Out of date', tone: 'warn', icon: 'clock' },
  CONTRADICTED: { label: 'Contradicted', tone: 'danger', icon: 'alert' },
};
const pct = (n: number) => `${Math.round(n * 100)}%`;

/** What the Critic did: every claim in the answer, the passages that entail or contradict it (NLI), and what was found. */
export function Verification({ answer: a }: { answer: Answer }) {
  const claims = a.claims ?? [];
  if (!a.outcome || a.outcome === 'not_needed') return null;
  const facts = claims.filter((c) => c.kind === 'fact');
  const rulings = claims.filter((c) => c.kind === 'ruling');
  return (
    <Stack gap={4}>
      {a.outcome === 'verified' ? (
        <Alert tone="ok" title="Verified">Each claim below was checked against the passage it cites with an NLI model ({a.checks?.nli_model}). Written by {a.writer}.</Alert>
      ) : a.outcome === 'unavailable' ? (
        <Alert tone="warn" title="The answer could not be written">{a.error}</Alert>
      ) : a.outcome === 'unchecked' ? (
        <Alert tone="warn" title="Not checked">The Critic is switched off in the trust rules, so these claims were not verified.</Alert>
      ) : (
        <Alert tone="danger" title="Not verified">The draft failed the Critic after {Math.max((a.rounds?.length ?? 1) - 1, 0)} revision(s), so no answer is shown. It has been escalated to a person.</Alert>
      )}
      {facts.length ? (
        <Disclosure summary={`How each claim was checked (${claims.length})`} defaultOpen={a.outcome !== 'verified'}>
          <ul className={s.list} role="list">
            {facts.map((c) => <ClaimRow key={c.id} c={c} />)}
            {rulings.map((c) => (
              <li key={c.id} className={s.claim}>
                <div className={s.head}><Badge tone={VERDICT[c.verdict].tone} icon={VERDICT[c.verdict].icon} size="sm">{VERDICT[c.verdict].label}</Badge><span className={s.kind}>Ruling, compared with the Resolver</span></div>
                <p>{c.text}</p>
                {c.reasons.map((r) => <p key={r.message} className={s.problem}>{r.message}</p>)}
              </li>
            ))}
          </ul>
        </Disclosure>
      ) : null}
      {a.contradictions?.length ? (
        <Disclosure summary={`Passages that contradict each other (${a.contradictions.length})`}>
          <ul className={s.list} role="list">
            {a.contradictions.map((c, i) => (
              <li key={i} className={s.claim}>
                <p><strong>{c.a.doc_id ?? 'A document'}</strong> (clause {c.a.clause_no}) and <strong>{c.b.doc_id ?? 'a document'}</strong> (clause {c.b.clause_no}) contradict each other ({pct(c.contradiction)} sure).</p>
                <p className={s.meta}>{c.explained ? `Explained by the trust rules: ${c.how}.` : `Not explained: ${c.how}.`}</p>
              </li>
            ))}
          </ul>
        </Disclosure>
      ) : null}
    </Stack>
  );
}

function ClaimRow({ c }: { c: Claim }) {
  const v = VERDICT[c.verdict];
  const label = (r: Claim['entailed_by'][number]) => `${r.doc_id ?? 'a document without an id'} clause ${r.clause_no ?? '-'}`;
  return (
    <li className={s.claim}>
      <div className={s.head}>
        <Badge tone={v.tone} icon={v.icon} size="sm">{v.label}</Badge>
        <span className={s.kind}>{c.role === 'applies' ? 'Applies' : c.role === 'not_used' ? 'Set aside' : c.role === 'conflicting' ? 'In conflict' : 'Fact'} · {c.cites.join(', ') || 'no citation'}</span>
      </div>
      <p>{c.text}</p>
      {c.entailed_by.length ? <p className={s.meta}>Entailed by {c.entailed_by.slice(0, 3).map((r) => `${label(r)} (${pct(r.entailment)})`).join('; ')}.</p> : null}
      {c.contradicted_by.length ? (
        <p className={s.meta}>
          Contradicted by {c.contradicted_by.slice(0, 3).map((r) => `${label(r)} (${pct(r.contradiction)}, ${r.in_force ? 'in force' : 'not in force: ' + r.why})`).join('; ')}.
        </p>
      ) : null}
      {c.reasons.map((r) => <p key={r.message} className={s.problem}>{r.message}</p>)}
    </li>
  );
}
