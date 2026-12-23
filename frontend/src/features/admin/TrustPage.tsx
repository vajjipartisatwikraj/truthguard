import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { TrustConfig, TrustVersion } from '@/api/types';
import { useAuth } from '@/auth/AuthProvider';
import { Alert, Button, Checkbox, ErrorState, Field, LoadingBlock, PageHeader, Panel, SegmentedControl, Select, Stack, Switch, TextField, Timeline, useToast } from '@/ui';
import { docType, fmtDateTime, shortHash } from '@/lib/format';
import c from '../common.module.css';
import s from './TrustPage.module.css';

const DOC_TYPES = ['DIRECTIVE', 'POLICY', 'AMENDMENT', 'CIRCULAR', 'NOTICE', 'FAQ'];
const LINKS: { id: string; label: string; hint: string }[] = [
  { id: 'replaces', label: 'Replaces', hint: 'A newer document replaces an older one.' },
  { id: 'amends', label: 'Amends', hint: 'A document changes one clause of another.' },
  { id: 'withdraws', label: 'Withdraws', hint: 'A document cancels a rule with no replacement.' },
  { id: 'temporarily_overrides', label: 'Temporarily overrides', hint: 'A rule is replaced between two dates.' },
];

export function TrustPage() {
  const { me } = useAuth();
  const canEdit = me?.role === 'admin';
  const qc = useQueryClient();
  const toast = useToast();
  const current = useQuery({ queryKey: ['trust'], queryFn: () => api.get<TrustVersion>('/api/trust-config') });
  const history = useQuery({ queryKey: ['trust-history'], queryFn: () => api.get<{ items: TrustVersion[] }>('/api/trust-config/history') });
  const [draft, setDraft] = useState<TrustConfig | null>(null);
  const [note, setNote] = useState('');

  useEffect(() => { if (current.data) setDraft(current.data.config); }, [current.data]);
  const save = useMutation({
    mutationFn: () => api.put<TrustVersion>('/api/trust-config', { config: draft, note }),
    onSuccess: (v) => {
      qc.invalidateQueries({ queryKey: ['trust'] }); qc.invalidateQueries({ queryKey: ['trust-history'] }); qc.invalidateQueries({ queryKey: ['register'] }); qc.invalidateQueries({ queryKey: ['dashboard'] });
      setNote(''); toast(v.unchanged ? 'Nothing changed.' : `Saved as version ${v.version}. It applies to the next question.`);
    },
  });

  if (current.isLoading || !draft) return <LoadingBlock />;
  if (current.isError) return <ErrorState error={current.error} onRetry={() => current.refetch()} />;
  const set = (patch: Partial<TrustConfig>) => setDraft({ ...draft, ...patch });
  const num = (v: string): number | null => (v.trim() === '' || Number.isNaN(Number(v)) ? null : Number(v));
  const dirty = JSON.stringify(draft) !== JSON.stringify(current.data!.config);

  return (
    <>
      <PageHeader title="Trust rules" description={`Which source wins when documents disagree. Version ${current.data!.version}, ${canEdit ? 'editable' : 'read-only for auditors'}. Every change is written to a hash-chained audit file.`} />
      <div className={c.cols2}>
        <fieldset className={s.fs} disabled={!canEdit}>
        <Stack gap={6}>
          <Panel title="Policy">
            <Stack gap={4}>
              <SegmentedControl label="Policy" value={draft.policy} onChange={(v) => set({ policy: v })} options={[{ value: 'authority_gate', label: 'Authority gate' }, { value: 'date_first', label: 'Date first' }]} />
              <p className={c.muted}>
                {draft.policy === 'authority_gate'
                  ? 'A document with no explicit link cannot override one of higher authority. Among equal authority the latest effective date wins.'
                  : 'The latest effective date wins. Authority only breaks a tie between documents with the same date.'}
              </p>
            </Stack>
          </Panel>
          <Panel title="Authority by document type" description="0 is for directives and outranks everything. 1 is the next highest, 9 the lowest.">
            <div className={s.grid}>
              {DOC_TYPES.map((t) => (
                <Field key={t} label={docType(t)}><TextField type="number" inputMode="numeric" min={0} max={9} value={draft.authority[t]} onChange={(e) => set({ authority: { ...draft.authority, [t]: Number(e.target.value) } })} /></Field>
              ))}
            </div>
          </Panel>
          <Panel title="Links that count as supersession" description="Only links stated in a document's own text are used.">
            <Stack gap={3}>
              {LINKS.map((l) => (
                <Checkbox key={l.id} label={l.label} hint={l.hint} checked={draft.link_types.includes(l.id)}
                  onChange={(on) => set({ link_types: on ? [...draft.link_types, l.id] : draft.link_types.filter((x) => x !== l.id) })} />
              ))}
            </Stack>
          </Panel>
          <Panel title="Checks and thresholds">
            <Stack gap={4}>
              <Switch label="Relevance check" hint="When the closest rule is about a different topic than the question, answer 'Not covered' instead of using it." checked={draft.relevance_gate ?? true} onChange={(v) => set({ relevance_gate: v })} />
              <Field label="Who writes the answer" hint="The language model (Gemini Flash) needs the GEMINI_API_KEY environment variable on the server. The rule-based drafter writes from the Resolver's facts. Either way, the Critic checks every claim.">
                <Select value={draft.synthesizer ?? 'rules'} onChange={(e) => set({ synthesizer: e.target.value as 'gemma' | 'rules' })}>
                  <option value="rules">Rule-based drafter</option><option value="gemma">Language model (Gemini Flash)</option>
                </Select>
              </Field>
              <div className={s.grid}>
                <Field label="NLI threshold" hint="How sure the NLI model must be to count a passage as supporting or contradicting a claim (0.5 to 0.99)."><TextField type="number" step="0.05" min={0.5} max={0.99} value={draft.nli_threshold ?? 0.8} onChange={(e) => set({ nli_threshold: Number(e.target.value) })} /></Field>
                <Field label="Revisions allowed" hint="How many times a rejected draft goes back to the writer (0 to 3)."><TextField type="number" min={0} max={3} value={draft.max_revisions ?? 2} onChange={(e) => set({ max_revisions: Number(e.target.value) })} /></Field>
              </div>
              <Switch label="Critic" hint="A second look that can revise the answer or turn it into 'not covered'." checked={draft.critic_enabled} onChange={(v) => set({ critic_enabled: v })} />
              <div className={s.grid}>
                <Field label="Minimum rule score" hint="Below this the question counts as not covered. Empty means no minimum."><TextField type="number" step="0.1" placeholder="No minimum" value={draft.min_score ?? ''} onChange={(e) => set({ min_score: num(e.target.value) })} /></Field>
                <Field label="Critic agreement floor" hint="Below this share of agreeing rankers the Critic declines."><TextField type="number" step="0.05" placeholder="Off" value={draft.insufficient_threshold ?? ''} onChange={(e) => set({ insufficient_threshold: num(e.target.value) })} /></Field>
              </div>
            </Stack>
          </Panel>
          {canEdit ? (
            <Panel title="Save a new version">
              <Stack gap={4}>
                <Field label="Reason for the change" hint="Recorded in the audit file."><TextField value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} /></Field>
                {save.isError ? <Alert tone="danger">{save.error.message}</Alert> : null}
                <div className={s.actions}>
                  <Button variant="primary" loading={save.isPending} disabled={!dirty || note.trim().length < 3 || draft.link_types.length === 0} onClick={() => save.mutate()}>Save version {current.data!.version + 1}</Button>
                  <Button variant="ghost" disabled={!dirty} onClick={() => setDraft(current.data!.config)}>Discard changes</Button>
                </div>
              </Stack>
            </Panel>
          ) : null}
        </Stack>
        </fieldset>
        <Panel title="History">
          {history.data ? (
            <Timeline items={history.data.items.map((v) => ({
              title: `Version ${v.version}`,
              meta: `${fmtDateTime(v.created_at)} · ${v.created_by} · audit ${shortHash(v.audit_hash, 8)}`,
              body: <><p>{v.note}</p><ul className={s.changes}>{(v.changes ?? []).map((x) => <li key={x}>{x}</li>)}</ul></>,
            }))} />
          ) : <LoadingBlock />}
        </Panel>
      </div>
    </>
  );
}
