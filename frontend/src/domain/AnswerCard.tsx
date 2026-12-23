import { useState } from 'react';
import { Link } from 'react-router-dom';
import type { Answer } from '@/api/types';
import { Button, Dialog, Disclosure, Field, Panel, Select, Stack, StatusBadge, STATUS_META, TextArea, TextField } from '@/ui';
import { fmtDate, ruleLabel, shortHash } from '@/lib/format';
import { ConflictComparison, SourceCitation } from './Sources';
import { Verification } from './Verification';
import { EscalationCard } from './Escalation';
import s from './AnswerCard.module.css';

interface Props {
  answer: Answer;
  onClarify?: (choice: { field: 'region' | 'subject' | 'facts'; value: string }) => void;
  onEscalate?: (reason: string) => Promise<unknown>;
  showPassportLink?: boolean;
}

const ANSWERED = ['CONSISTENT', 'CONFLICT_RESOLVED'];

/** The answer and everything needed to trust or challenge it. Same layout for every status. */
export function AnswerCard({ answer: a, onClarify, onEscalate, showPassportLink }: Props) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const answered = ANSWERED.includes(a.status) && a.outcome !== 'unavailable';
  const [pick, setPick] = useState('');
  const [fact, setFact] = useState('');
  const applied = a.sources.filter((x) => x.used);
  // The template sentence already contains the reason and source labels; show it without the [S1] markers and do not repeat the reason.
  const sentence = a.answer.replace(/\s*\[S\d+\]/g, '');
  const reasonShown = !sentence.includes(a.reason);
  const headline = answered ? (a.final_value === 'NONE_IN_FORCE' ? 'Withdrawn, no replacement' : a.final_value) : STATUS_META[a.status].meaning;

  const submit = async () => {
    if (!onEscalate) return;
    setBusy(true); setErr(null);
    try { await onEscalate(reason.trim()); setAsking(false); setReason(''); }
    catch (e) { setErr(e instanceof Error ? e.message : 'Could not escalate.'); }
    finally { setBusy(false); }
  };

  return (
    <Panel>
      <Stack gap={6}>
        <header className={s.head}>
          <StatusBadge status={a.status} />
          <span className={s.asOf}>As of {fmtDate(a.as_of)}{a.region ? ` · region ${a.region}` : ''}</span>
        </header>

        <div>
          <p className={s.question}>{a.text}</p>
          <p className={answered ? s.value : s.headline}>{headline}</p>
          <p className={s.sentence}>{sentence}</p>
        </div>

        {a.clarification && onClarify ? (
          <div className={s.clarify} role="group" aria-label={a.clarification.field === 'facts' ? 'Add a fact' : `Choose a ${a.clarification.field}`}>
            <p className={s.clarifyLabel}>{a.clarification.field === 'facts' ? (a.clarification.prompt ?? 'One more fact is needed.') : <>Which {a.clarification.field === 'subject' ? 'staff group or product' : a.clarification.field} do you mean?</>}</p>
            {a.clarification.field === 'region' ? (
              <div className={s.options}>
                {a.clarification.options.map((o) => <Button key={o} size="sm" onClick={() => onClarify({ field: 'region', value: o })}>{o}</Button>)}
              </div>
            ) : a.clarification.field === 'facts' ? (
              <div className={s.pick}>
                <TextField aria-label={a.clarification.attribute ?? 'Fact'} value={fact} maxLength={200} onChange={(e) => setFact(e.target.value)} placeholder="Say it in a sentence, for example: I was hired in March 2025." />
                <Button size="sm" variant="primary" disabled={!fact.trim()} onClick={() => onClarify({ field: 'facts', value: fact.trim() })}>Ask again</Button>
              </div>
            ) : (
              <div className={s.pick}>
                <Select aria-label="Staff group or product" value={pick} onChange={(e) => setPick(e.target.value)}>
                  <option value="">Choose one</option>
                  {a.clarification.options.map((o) => <option key={o} value={o}>{o}</option>)}
                </Select>
                <Button size="sm" variant="primary" disabled={!pick} onClick={() => onClarify({ field: 'subject', value: pick })}>Ask again</Button>
              </div>
            )}
          </div>
        ) : null}
        <div>
          <h3 className={s.h3}>Why</h3>
          {reasonShown ? <p className={s.why}>{a.reason}</p> : null}
          {a.rule_applied ? <p className={s.rule}>Deciding rule: {ruleLabel(a.rule_applied)}</p> : null}
          {a.matched_rule ? <p className={s.rule}>{answered ? 'Rule used' : 'Closest rule found'}: {a.matched_rule}{a.relevance?.enabled && a.relevance.probability != null ? ` (topic match ${Math.round(a.relevance.probability * 100)}%)` : ''}</p> : null}
        </div>

        {applied.length ? (
          <div className={s.block}>
            <h3 className={s.h3}>Source{applied.length > 1 ? 's' : ''} that apply</h3>
            {applied.map((c) => <SourceCitation key={c.chunk_id} source={c} label={c.label} />)}
          </div>
        ) : null}

        {a.sources.length > 1 ? (
          <Disclosure summary={`Compare all versions (${a.sources.length})`} defaultOpen={a.status === 'CONFLICT_RESOLVED' || a.status === 'UNRESOLVED'}>
            <ConflictComparison versions={a.sources} />
          </Disclosure>
        ) : null}

        <Verification answer={a} />

        {a.resolution_steps.length || (a.rounds ?? []).some((r) => r.route !== 'pass') ? (
          <Disclosure summary="How this was decided">
            <ol className={s.steps}>
              {a.resolution_steps.map((t, i) => <li key={i}>{t}</li>)}
              {(a.rounds ?? []).filter((r) => r.route !== 'pass').map((r) => <li key={`r${r.round}`}>Critic, round {r.round}: {r.route.replace('_', ' ')}{r.issues.length ? '. ' + r.issues.join('; ') : ''}</li>)}
            </ol>
            {!a.resolution_steps.length ? <p className={s.rule}>No filtering was needed.</p> : null}
          </Disclosure>
        ) : null}

        {a.escalation ? <EscalationCard e={a.escalation} /> : null}

        <footer className={s.foot}>
          <span className={s.meta}>
            Passport {showPassportLink ? <Link to={`/passports/${a.passport_hash}`}>{shortHash(a.passport_hash)}</Link> : <code>{shortHash(a.passport_hash)}</code>} · trust rules v{a.trust_version}
          </span>
          {onEscalate && !a.escalation ? <Button size="sm" icon="flag" onClick={() => setAsking(true)}>Escalate to a person</Button> : null}
        </footer>
      </Stack>

      <Dialog
        open={asking} onClose={() => setAsking(false)} title="Escalate to a person"
        footer={<><Button variant="ghost" onClick={() => setAsking(false)}>Cancel</Button><Button variant="primary" loading={busy} disabled={reason.trim().length < 3} onClick={submit}>Send to a knowledge admin</Button></>}
      >
        <Stack gap={4}>
          <p>A knowledge admin will check the sources and tell you which value applies.</p>
          <Field label="What looks wrong?" hint="One or two sentences are enough." error={err}>
            <TextArea data-autofocus value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </Field>
        </Stack>
      </Dialog>
    </Panel>
  );
}
