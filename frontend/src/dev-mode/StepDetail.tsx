import type { ReactNode } from 'react';
import { Badge, CodeBlock, KeyValue, StatusBadge, Table, type Column } from '@/ui';
import { fmtMs, ruleLabel } from '@/lib/format';
import { BY_LABEL, type CatalogStep, type Step } from './types';
import s from './StepDetail.module.css';

const STATUS_BADGE = { ok: ['ok', 'Done'], warn: ['warn', 'Needs attention'], fail: ['danger', 'Failed'], skipped: ['neutral', 'Skipped'] } as const;

/** Everything recorded about one step, in plain words first and raw data last. `bare` leaves out the heading, for a list that already shows it. */
export function StepDetail({ step, info, bare }: { step: Step; info?: CatalogStep; bare?: boolean }) {
  const [tone, word] = STATUS_BADGE[step.status];
  return (
    <div className={s.wrap}>
      {bare ? null : (
        <header className={s.head}>
          <h3 className={s.title}>{step.title}</h3>
          <Badge tone={tone} size="sm">{word}</Badge>
          {step.duration_ms != null ? <span className={s.time}>{fmtMs(step.duration_ms)}</span> : null}
        </header>
      )}
      {info ? (
        <div className={s.info}>
          {step.detail?.did ? null : <p>{info.does}</p>}
          <p className={s.where}>{info.by ? <>{BY_LABEL[info.by]} · </> : null}Code: <code>{info.where}</code></p>
        </div>
      ) : null}
      <Body step={step} />
    </div>
  );
}

/** Steps whose three parts say everything there is to say; the others also keep their full record underneath. */
const SELF_CONTAINED = new Set(['search_keywords', 'search_meaning', 'search_merge', 'relevance', 'scope', 'fetch_versions']);
/** Steps whose full record is the point, so it starts open. */
const OPEN_RECORD = new Set(['critic_cross_check', 'resolve']);

function Body({ step }: { step: Step }) {
  const d = step.detail;
  if (!(d.did && d.happened)) return <Record step={step} />;
  if (SELF_CONTAINED.has(step.key) || d.skipped) return <Parts d={d} />;
  return (
    <div className={s.stack}>
      <Parts d={d} />
      <details className={s.record} open={OPEN_RECORD.has(step.key)}>
        <summary>Full record</summary>
        <div className={s.recordBody}><Record step={step} /></div>
      </details>
    </div>
  );
}

function Record({ step }: { step: Step }) {
  const d = step.detail;
  if (d.skipped && !d.routed_rules) return <p>{d.skipped}</p>;
  switch (step.key) {
    case 'analyze':
      return <KeyValue items={[
        { label: 'Question', value: d.question }, { label: 'Search text', value: d.search_text },
        { label: 'As-of date', value: `${d.as_of} (${d.date_in_question ? 'taken from the question' : 'the reference date, because the question names no date'})` },
        { label: 'Region', value: d.region ?? 'not named' }, { label: 'Asks for', value: d.asks_for + (d.supported ? '' : ' (not supported, so the question is turned away)') },
        ...(d.parts ? [{ label: 'Policy question', value: d.parts.map((p: any) => p.question + ' (' + p.answer + ')').join(' | ') }] : []),
        ...(d.facts?.length ? [{ label: 'About the person', value: d.facts.map((f: any) => f.name + ': ' + f.value).join(', ') }] : []),
        ...(d.understood_by ? [{ label: 'Read by', value: d.understood_by + (d.note ? ' (' + d.note + ')' : '') }] : []),
      ]} />;
    case 'understand':
      return <KeyValue items={[
        { label: 'Question', value: d.question }, { label: 'Search text', value: d.search_text },
        { label: 'As-of date', value: `${d.as_of} (${d.date_in_question ? 'taken from the question' : 'the reference date, because the question names no date'})` },
        { label: 'Region', value: d.region ?? 'not named' },
      ]} />;
    case 'retrieve': return <Retrieve d={d} />;
    case 'applies': return <Applies d={d} />;
    case 'resolve': return <Resolve d={d} />;
    case 'critic': return <Critic d={d} />;
    case 'critic_citation_check':
      return d.problems?.length ? <ol className={s.rules}>{d.problems.map((p: any, i: number) => <li key={i}><strong>{p.claim}</strong>: {p.message}</li>)}</ol> : <p>All {d.claims_checked} claims cite sources that exist, and every value in a claim appears in the passage it cites.</p>;
    case 'critic_cross_check': return <CrossCheck d={d} />;
    case 'critic_split_claims':
      return <ol className={s.rules}>{(d.claims ?? []).map((c: any) => <li key={c.id}><strong>{c.id} ({c.kind})</strong> {c.text} <span className={s.sub}>cites {(c.cites ?? []).join(', ') || 'nothing'}</span></li>)}</ol>;
    case 'critic_argue_claims': return <Argue d={d} />;
    case 'critic_date_scope':
      return (
        <div className={s.stack}>
          <p>As of {d.as_of}{d.region ? ', region ' + d.region : ''}.</p>
          {d.issues?.length ? <ol className={s.rules}>{d.issues.map((x: string, i: number) => <li key={i}>{x}</li>)}</ol> : <p>No date or scope problem found.</p>}
          <div className={s.chips}>{(d.claims ?? []).map((c: any) => <Badge key={c.id} size="sm" tone={c.in_force === false ? 'warn' : 'ok'}>{c.id}: {c.in_force === null ? 'n/a' : c.in_force ? 'in force' : 'not in force'}</Badge>)}</div>
        </div>
      );
    case 'critic_judge':
      return (
        <div className={s.stack}>
          <div className={s.chips}><Badge tone={d.route === 'pass' ? 'ok' : d.route === 'cannot_resolve' ? 'danger' : 'warn'}>Route: {String(d.route).replace('_', ' ')}</Badge>{Object.entries(d.verdicts ?? {}).map(([k, v]) => <Badge key={k} size="sm">{String(v)} {k.toLowerCase()}</Badge>)}</div>
          {d.issues?.length ? <ol className={s.rules}>{d.issues.map((x: string, i: number) => <li key={i}>{x}</li>)}</ol> : null}
          {d.outranked?.length ? <p>Outranked by the trust rules (disclosed, not blocking): {d.outranked.map((o: any) => o.passage.doc_id ?? 'a document').join(', ')}.</p> : null}
        </div>
      );
    case 'route':
      return <KeyValue items={[{ label: 'Route', value: String(d.route).replace('_', ' ') }, { label: 'Goes to', value: d.goes_to ?? 'Resolver' }, { label: 'Sent back with', value: d.issues?.length ? d.issues.join(' | ') : 'nothing to fix' }, { label: 'Action', value: d.action ? `Resolve again: ${d.action.type}` : 'none' }]} />;
    case 'finalize':
      return <KeyValue items={[{ label: 'Status', value: d.status }, { label: 'Outcome', value: d.outcome }, { label: 'Escalated to a person', value: d.escalated ? 'yes' : 'no' }, { label: 'Sources cited', value: String(d.cited) },
        ...(d.checked_numbers ? [{ label: 'Numbers in the answer', value: String(d.checked_numbers) }] : []), ...(d.calculation ? [{ label: 'Computed', value: String(d.calculation) }] : [])]} />;
    case 'synthesize':
      if (d.claims) return (
        <div className={s.stack}>
          <KeyValue items={[{ label: 'Written by', value: d.writer }, { label: 'Answer', value: d.answer }, ...(d.fixing?.length ? [{ label: 'Fixing', value: d.fixing.join(' | ') }] : [])]} />
          <ol className={s.rules}>{d.claims.map((c: any) => <li key={c.id}><strong>{c.id} ({c.kind}{c.role ? ', ' + c.role : ''})</strong> {c.text} <span className={s.sub}>{c.cites?.length ? 'cites ' + c.cites.join(', ') : c.basis ? 'basis: ' + c.basis : ''}</span></li>)}</ol>
        </div>
      );
      if (d.skipped || d.error) return <p>{d.skipped ?? d.error}</p>;
      return (
        <div className={s.stack}>
          <KeyValue items={[{ label: 'Answer', value: d.text }, { label: 'Written by', value: d.method }]} />
          <div className={s.chips}>
            {Object.entries(d.checks ?? {}).filter(([, v]) => typeof v === 'boolean').map(([k, v]) => (
              <Badge key={k} tone={v ? 'ok' : 'danger'} icon={v ? 'check' : 'x'} size="sm">{k.replace(/_/g, ' ')}</Badge>
            ))}
          </div>
        </div>
      );
    case 'passport':
      return <KeyValue items={[{ label: 'Hash', value: <code className={s.hash}>{d.hash}</code> }, { label: 'Trust rules version', value: `v${d.trust_config_version}` }, { label: 'Stored in', value: d.written_to }]} />;
    default: return <Generic d={d} />;
  }
}

/** One step in three short parts: what came out of it, what it did, and what goes to the next step. */
function Parts({ d }: { d: Record<string, any> }) {
  const items: { label: string; note?: string }[] = d.items ?? [];
  return (
    <div className={s.parts}>
      <div className={s.part}><p className={s.partLabel}>What happened</p><p>{d.happened}</p></div>
      <div className={s.part}><p className={s.partLabel}>What it did</p><p>{d.did}</p></div>
      <div className={s.part}>
        <p className={s.partLabel}>Passed on</p>
        <p>{d.passes}</p>
        {items.length ? <ul className={s.passList}>{items.map((x, i) => <li key={i}><span>{x.label}</span>{x.note ? <span className={s.sub}>{x.note}</span> : null}</li>)}</ul> : null}
        {d.more > 0 ? <p className={s.sub}>and {d.more} more</p> : null}
      </div>
    </div>
  );
}

/** Older recorded runs: the whole retrieval was one step. */
function Retrieve({ d }: { d: Record<string, any> }) {
  const names: [string, string][] = [['bm25', 'Keyword search'], ['vector', 'Vector search'], ['fused', 'Fused'], ['ce', 'Cross-encoder']];
  const present = names.filter(([k]) => d.rankers?.[k]);
  const depth = Math.max(0, ...present.map(([k]) => d.rankers[k].length));
  const rows = Array.from({ length: depth }, (_, i) => i);
  const cols: Column<number>[] = [
    { key: 'rank', header: '#', cell: (i) => i + 1, width: '2rem' },
    ...present.map(([k, label]): Column<number> => ({ key: k, header: label, cell: (i) => <span className={s.card}>{d.rankers[k][i]?.card ?? ''}</span> })),
  ];
  return (
    <div className={s.stack}>
      <p className={s.lead}>Rules chosen for this question{d.min_score != null ? ` (minimum score ${d.min_score})` : ''}:</p>
      <ol className={s.rules}>
        {(d.routed_rules ?? []).map((r: any) => <li key={r.rule_key}><span>{r.card}</span>{r.score != null ? <Badge size="sm">score {Number(r.score).toFixed(2)}</Badge> : null}</li>)}
      </ol>
      {d.relevance?.enabled ? <p className={s.lead}>Relevance check: topic match {Math.round((d.relevance.probability ?? 0) * 100)}% for "{d.relevance.topic}", {d.relevance.ok ? 'passed' : 'rejected, so the answer is Not covered'}.</p> : null}
      <p className={s.lead}>How each ranker ordered the rules:</p>
      <Table caption="Rankings" columns={cols} rows={rows} rowKey={(i) => String(i)} />
      <p className={s.lead}>{d.candidate_clauses} candidate clauses were passed on, every version of each chosen rule first.</p>
    </div>
  );
}

/** Every rule on the topic against the facts the person gave: which one is written for them. */
function Applies({ d }: { d: Record<string, any> }) {
  const rules: any[] = d.rules ?? [];
  const tone = (x: string) => (x === 'yes' ? 'ok' : x === 'no' ? 'neutral' : 'warn') as 'ok' | 'neutral' | 'warn';
  const word = (x: string) => (x === 'yes' ? 'Applies' : x === 'no' ? 'Does not apply' : 'Cannot tell');
  const cols: Column<any>[] = [
    { key: 'r', header: 'Rule', cell: (x) => <><strong>{x.value ?? '—'}</strong><span className={s.sub}>{x.rule}</span></> },
    { key: 'c', header: 'When', cell: (x) => (x.conditions ?? []).map((c: any) => `${c.attribute} ${c.relation} ${c.value}`).join('; ') || 'always', hideBelow: 'sm' },
    { key: 's', header: 'For this person', cell: (x) => <Badge size="sm" tone={tone(x.state)}>{word(x.state)}</Badge> },
  ];
  return (
    <div className={s.stack}>
      {d.facts?.length ? <p>Facts the person gave: {d.facts.map((f: any) => `${String(f.name).replace(/_/g, ' ')} ${f.value}`).join('; ')}.</p> : null}
      {rules.length ? <Table caption="Rules on this topic" columns={cols} rows={rules} rowKey={(x) => `${x.rule}|${x.value}`} /> : null}
      {d.caveats?.length ? <><p className={s.lead}>Also said about it</p><ol className={s.rules}>{d.caveats.map((c: any, i: number) => <li key={i}>{typeof c === 'string' ? c : c.text ?? JSON.stringify(c)}</li>)}</ol></> : null}
    </div>
  );
}
function Resolve({ d }: { d: Record<string, any> }) {
  const rows = [...(d.winners ?? []).map((w: any) => ({ ...w, applies: true })), ...(d.not_used ?? []).map((w: any) => ({ ...w, applies: false }))];
  const cols: Column<any>[] = [
    { key: 'doc', header: 'Document', cell: (x) => <><strong>{x.doc_id ?? 'No id'}</strong><span className={s.sub}>{x.doc_type} · clause {x.clause_no}</span></> },
    { key: 'v', header: 'Value', cell: (x) => x.value ?? '—' },
    { key: 'a', header: 'Authority', cell: (x) => x.authority ?? '?', hideBelow: 'sm' },
    { key: 'e', header: 'Effective', cell: (x) => x.effective_date ?? 'unknown', hideBelow: 'sm' },
    { key: 'o', header: 'Outcome', cell: (x) => x.applies ? <Badge tone="ok" size="sm" icon="check">Applies</Badge> : <span><Badge size="sm">Not used</Badge><span className={s.sub}>{x.why}</span></span> },
  ];
  return (
    <div className={s.stack}>
      <div className={s.chips}><StatusBadge status={d.status} />{d.final_value ? <strong>{d.final_value}</strong> : null}</div>
      <KeyValue items={[{ label: 'Deciding rule', value: ruleLabel(d.rule_applied) || 'none' }, { label: 'Reason', value: d.reason }, { label: 'Policy', value: String(d.policy).replace('_', ' ') }]} />
      {d.steps?.length ? <><p className={s.lead}>What the Resolver did, in order:</p><ol className={s.rules}>{d.steps.map((t: string, i: number) => <li key={i}>{t}</li>)}</ol></> : null}
      {rows.length ? <Table caption="Sources" columns={cols} rows={rows} rowKey={(x) => x.chunk_id} /> : null}
    </div>
  );
}

function Critic({ d }: { d: Record<string, any> }) {
  if (d.reason) return <p>{d.reason}</p>;
  return (
    <div className={s.stack}>
      <p>{d.changed_answer ? 'The Critic changed the answer.' : 'The Critic found nothing to change.'}</p>
      <ol className={s.rules}>
        {(d.rounds ?? []).map((r: any) => (
          <li key={r.round}>
            <span><strong>Round {r.round}: {String(r.verdict).replace(/_/g, ' ').toLowerCase()}</strong>{r.reason ? `. ${r.reason}` : ''}
              {r.alignment ? <span className={s.sub}>Rankers agree on this rule for {r.alignment.agreement == null ? 'n/a' : Math.round(r.alignment.agreement * 100) + '%'} of votes ({r.alignment.voters} voters)</span> : null}
              {r.defender ? <span className={s.sub}>Defender: {r.defender.supported ? 'a cited clause supports the value' : 'no clause supports the value'}. Challenger: {r.challenger?.unexcluded_counter_evidence?.length ?? 0} counter-sources left, {r.challenger?.excluded_with_reason ?? 0} excluded with a reason.</span> : null}
            </span>
          </li>
        ))}
      </ol>
      {d.changed_answer ? <KeyValue items={[{ label: 'Before', value: `${d.before.status}: ${d.before.value ?? 'none'}` }, { label: 'After', value: `${d.after.status}: ${d.after.value ?? 'none'}` }]} /> : null}
    </div>
  );
}

function Generic({ d }: { d: Record<string, any> }) {
  const flat = Object.entries(d).filter(([, v]) => v === null || ['string', 'number', 'boolean'].includes(typeof v));
  const nested = Object.fromEntries(Object.entries(d).filter(([, v]) => v !== null && typeof v === 'object'));
  const show = (v: unknown): ReactNode => (v === null || v === undefined ? '—' : typeof v === 'boolean' ? (v ? 'yes' : 'no') : String(v));
  return (
    <div className={s.stack}>
      {flat.length ? <KeyValue items={flat.map(([k, v]) => ({ label: k.replace(/_/g, ' '), value: show(v) }))} /> : null}
      {Object.keys(nested).length ? <CodeBlock code={JSON.stringify(nested, null, 2)} label="Details" /> : null}
      {!flat.length && !Object.keys(nested).length ? <p className={s.lead}>No further detail was recorded for this step.</p> : null}
    </div>
  );
}

/** One retrieved passage: where it comes from, when it applies, and what it says. */
function Passage({ p }: { p: Record<string, any> }) {
  return (
    <div className={s.passage}>
      <p className={s.passHead}><strong>{p.doc_id ?? 'No id'}</strong> {p.doc_type ? `(${String(p.doc_type).toLowerCase()})` : ''} · clause {p.clause_no ?? '-'}</p>
      <p className={s.passMeta}>
        effective {p.effective_date ?? 'unknown'} · authority {p.authority ?? '?'}
        {' '}<Badge size="sm" tone={p.in_force ? 'ok' : 'warn'}>{p.in_force ? 'in force' : 'not in force'}</Badge>
      </p>
      {p.in_force === false && p.why ? <p className={s.passMeta}>{p.why}</p> : null}
      <p className={s.passText}>{p.text}</p>
    </div>
  );
}

function CrossCheck({ d }: { d: Record<string, any> }) {
  const pairs: any[] = d.contradictions ?? [];
  const retrieved: any[] = d.retrieved ?? [];
  return (
    <div className={s.stack}>
      <p>{d.passages} passages were retrieved. NLI compared {d.related_pairs} {d.related_pairs === 1 ? 'pair' : 'pairs'} that {d.related_pairs === 1 ? 'is' : 'are'} about the same rule. A pair counts as contradicting at {Math.round((d.nli_threshold ?? 0.8) * 100)}% confidence or more.</p>

      <p className={s.lead}>Conflicting pairs{pairs.length ? ` (${pairs.length})` : ''}</p>
      {pairs.length ? pairs.map((c, i) => (
        <div key={i} className={s.pair}>
          <Passage p={c.a} />
          <p className={s.vs}>
            <Badge tone="danger" size="sm" icon="x">contradict · {Math.round(c.contradiction * 100)}% confidence</Badge>
            <span className={s.sub}>
              {c.how ? `${c.explained ? 'Explained' : 'Not explained'}: ${c.how}`
                : c.a.in_force && c.b.in_force ? 'Both are in force, so the Resolver decides which applies.' : 'One is not in force, so the trust rules set it aside.'}
            </span>
          </p>
          <Passage p={c.b} />
        </div>
      )) : <p>No two passages contradict each other.</p>}

      {retrieved.length ? (
        <>
          <p className={s.lead}>Passages retrieved ({retrieved.length})</p>
          <ul className={s.found}>
            {retrieved.map((p, i) => (
              <li key={p.chunk_id ?? i}>
                <details>
                  <summary>
                    <span className={s.foundMain}>{p.label ? <Badge size="sm">{p.label}</Badge> : null} <strong>{p.doc_id ?? 'No id'}</strong> clause {p.clause_no ?? '-'}</span>
                    <span className={s.sub}>{p.effective_date ?? 'no date'}{p.in_force ? '' : ' · not in force'}{p.compared ? ' · compared' : ''}</span>
                  </summary>
                  <p className={s.passText}>{p.text}</p>
                </details>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </div>
  );
}

function Argue({ d }: { d: Record<string, any> }) {
  return (
    <div className={s.stack}>
      <p>For each claim: premise = a passage, hypothesis = the claim. A passage counts as supporting at {d.entail_threshold} or more entailment, and as contradicting at {d.contradict_threshold} or more contradiction.</p>
      {(d.claims ?? []).map((c: any) => (
        <div key={c.id}>
          <p><strong>{c.id}</strong>: {c.checked} passages checked, {c.supporting} supporting, {c.contradicting} contradicting.</p>
          <ul className={s.rules}>
            {c.pro.slice(0, 3).map((r: any, i: number) => <li key={'p' + i}>Supports ({Math.round(r.entailment * 100)}%): {r.doc_id ?? 'a document'} clause {r.clause_no}, {r.via}, {r.in_force ? 'in force' : 'not in force'}</li>)}
            {c.con.slice(0, 3).map((r: any, i: number) => <li key={'c' + i}>Contradicts ({Math.round(r.contradiction * 100)}%): {r.doc_id ?? 'a document'} clause {r.clause_no}, {r.via}, {r.in_force ? 'in force' : 'not in force: ' + r.why}</li>)}
          </ul>
        </div>
      ))}
    </div>
  );
}