/**
 * A recorded run told as a story: the stages it went through, in the order it went through them, each with one or two
 * plain sentences about what came out. Pure, so it can be tested without a browser.
 *
 * A "visit" is a stretch of consecutive steps in the same stage. A revision shows up as a later visit to an earlier stage;
 * a question with several parts is answered part by part, and each part has its own visits.
 */
import { STATUS_META, type AnswerStatus } from '@/ui';
import { fmtBytes } from '@/lib/format';
import type { Pipeline, Step, StepStatus } from './types';

export interface Visit {
  /** Stage key (`agents[].key`), or the step key for a pipeline without stages. */
  stage: string;
  /** 1-based place of the stage in the pipeline, as drawn on the How it works page. */
  number: number;
  title: string;
  part: number;
  /** How many times this stage has been visited so far in this part (2 = the first rewrite). */
  round: number;
  steps: number[];
}

const statusWord = (s?: string) => (s ? STATUS_META[s as AnswerStatus]?.label ?? s.replace(/_/g, ' ').toLowerCase() : '');
const quote = (s?: string, n = 160) => (s ? `“${s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s}”` : '');
const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`;
const first = <T,>(xs?: T[]) => (xs && xs.length ? xs[0] : undefined);

/** "Part 2: Synthesize the draft (round 2)" -> part 2. Runs of a single question have no prefix. */
export function partOf(step: { title: string }): number {
  const m = /^Part (\d+): /.exec(step.title);
  return m ? Number(m[1]) : 1;
}
/** The step's title without the part prefix and the round suffix. */
export function plainTitle(step: { title: string }): string {
  return step.title.replace(/^Part \d+: /, '').replace(/ \(round \d+\)$/, '');
}

/**
 * Which stage a recorded step belongs to. A Route is the Critic's when it sends the draft back on its own findings, and the
 * Resolver's when it compares the draft with the decision (that one carries a `note`).
 */
export function stageOf(step: Step, pipeline?: Pipeline): string | undefined {
  if (!pipeline?.agents) return undefined;
  if (step.key === 'route') return step.detail?.note ? 'resolver' : 'critic';
  if (step.key === 'retrieve') return 'retriever';            // runs recorded before retrieval was split into steps
  return pipeline.steps.find((x) => x.key === step.key)?.agent;
}

export function buildVisits(steps: Step[], pipeline?: Pipeline): Visit[] {
  const agents = pipeline?.agents ?? [];
  const out: Visit[] = [];
  const seen = new Map<string, number>();
  steps.forEach((st, i) => {
    const part = partOf(st);
    const stageKey = stageOf(st, pipeline);
    const key = stageKey ?? `step:${i}`;                   // without stages every step stands alone
    const last = out[out.length - 1];
    if (last && stageKey && last.stage === key && last.part === part) { last.steps.push(i); return; }
    const k = `${part}|${key}`;
    const round = (seen.get(k) ?? 0) + 1;
    seen.set(k, round);
    const ai = stageKey ? agents.findIndex((a) => a.key === stageKey) : -1;
    const ci = pipeline?.steps.findIndex((x) => x.key === st.key) ?? -1;
    out.push({
      stage: key,
      number: ai >= 0 ? ai + 1 : ci >= 0 ? ci + 1 : out.length + 1,
      title: ai >= 0 ? agents[ai].title : stageKey ? stageKey : plainTitle(st),
      part, round, steps: [i],
    });
  });
  return out;
}

/** The outcome of a stretch of steps: a failure wins, otherwise the last step that did something says how it ended. */
export function visitStatus(steps: Step[]): StepStatus {
  if (steps.some((s) => s.status === 'fail')) return 'fail';
  const acted = steps.filter((s) => s.status !== 'skipped');
  return acted.length ? acted[acted.length - 1].status : 'skipped';
}

/** One plain sentence about what a step did. */
export function stepSummary(step: Step): string {
  const d = step.detail ?? {};
  if (d.skipped && typeof d.skipped === 'string') return d.skipped;
  if (d.error && typeof d.error === 'string' && step.status === 'fail') return `Failed: ${d.error}.`;
  switch (step.key) {
    case 'analyze':
      if (d.supported === false) return `Turned away: the question asks for ${d.asks_for}, which this system does not answer.`;
      return `Policy question: ${quote(d.search_text ?? d.question)}${d.understood_by ? ` (read by ${d.understood_by})` : ''}.`;
    case 'synthesize': {
      const n = (d.claims ?? []).length;
      const by = String(d.writer ?? 'The writer').replace(/ \(.*\)$/, '');
      return d.fixing?.length
        ? `${by} rewrote the draft (${plural(n, 'claim')}), fixing: ${first<string>(d.fixing)}`
        : `${by} wrote a draft with ${plural(n, 'claim')}, from ${d.written_with ?? 'the passages'}.`;
    }
    case 'critic_citation_check':
      return d.problems?.length ? `${plural(d.problems.length, 'problem')}: ${d.problems[0].message ?? d.problems[0]}` : `All ${plural(d.claims_checked ?? 0, 'claim')} cite a source that states their value.`;
    case 'critic_cross_check': {
      const c = Array.isArray(d.contradictions) ? d.contradictions.length : Number(d.contradictions ?? 0);
      return c ? `${plural(d.passages ?? 0, 'passage')} compared. ${plural(c, 'pair')} of current passages disagree; the Resolver decides between them.` : `${plural(d.passages ?? 0, 'passage')} compared. None contradict each other.`;
    }
    case 'critic_split_claims': return `${plural((d.claims ?? []).length, 'claim')}, one value each.`;
    case 'critic_argue_claims': {
      const cs: any[] = d.claims ?? [];
      const ok = cs.filter((c) => (c.supporting ?? 0) > 0).length;
      return `${ok} of ${plural(cs.length, 'claim')} have a passage that supports them.`;
    }
    case 'critic_date_scope': {
      const n = Object.keys(d.out_of_date ?? {}).length;
      return n ? `${plural(n, 'cited passage')} out of date on ${d.as_of}.` : `Every cited passage is in force on ${d.as_of}.`;
    }
    case 'critic_judge': {
      const v = Object.entries(d.verdicts ?? {}).map(([k, n]) => `${n} ${k.toLowerCase().replace(/_/g, ' ')}`).join(', ');
      return d.route === 'pass' ? `Passed${v ? ` (${v})` : ''}. Goes to the ${d.goes_to ?? 'Resolver'}.` : `Sent back${v ? ` (${v})` : ''}: ${first<string>(d.issues) ?? 'see the issues'}`;
    }
    case 'resolve': return `${statusWord(d.status)}${d.final_value ? `: ${d.final_value}` : ''}. ${d.reason ?? ''}`.trim();
    case 'route':
      return d.route === 'pass' ? `The draft agrees with the decision. Goes to ${d.goes_to ?? 'Finalize'}.` : `Sent back to the writer: ${first<string>(d.issues) ?? 'see the issues'}`;
    case 'finalize': return `${statusWord(d.status)}, ${plural(d.cited ?? 0, 'source')} cited${d.escalated ? ', escalated to a person' : ''}.${d.checked_numbers ? ` Numbers: ${d.checked_numbers}.` : ''}`;
    case 'passport': return d.hash ? `Recorded in the audit chain as ${String(d.hash).slice(0, 12)}…` : 'Recorded in the audit chain.';
    // ---- adding a document
    case 'file': return d.filename ? `${d.filename}${d.total > 1 ? ` (file ${d.index} of ${d.total})` : ''}.` : 'File picked up.';
    case 'intake': return d.exact_duplicate ? 'The same file is already in the library, so it is skipped.' : `New file${d.bytes ? `, ${fmtBytes(d.bytes)}` : ''}.`;
    case 'parse': return `${plural(d.pages ?? 0, 'page')} read as ${String(d.method ?? 'text').replace(/_/g, ' ')}${d.confidence != null && d.confidence < 1 ? `, ${Math.round(d.confidence * 100)}% confidence` : ''}${d.low_confidence_pages?.length ? `; ${plural(d.low_confidence_pages.length, 'page')} to review` : ''}.`;
    case 'chunk': return `${plural(d.chunks ?? 0, 'chunk')}: ${Object.entries(d.by_kind ?? {}).map(([k, n]) => `${n} ${k.replace(/_/g, ' ')}${Number(n) === 1 ? '' : 's'}`).join(', ')}.`;
    case 'llm_extract': return `${plural(d.facts ?? 0, 'rule')} read from ${plural(d.candidates ?? 0, 'clause')}${d.calls != null ? ` in ${plural(d.calls, 'model call')}` : ''}${d.rejected ? `, ${d.rejected} rejected` : ''}.`;
    case 'canonical': return (d.topics_merged || d.groups_merged) ? `${plural(d.topics_merged ?? 0, 'topic name')} and ${plural(d.groups_merged ?? 0, 'group name')} matched to names already in the library.` : 'Every rule name was already known.';
    case 'metadata': return [d.doc_id, d.doc_type && String(d.doc_type).toLowerCase(), d.status && String(d.status).toLowerCase(), d.authority != null && `authority ${d.authority}`].filter(Boolean).join(', ') + '.';
    case 'mask': return d.pii_entries ? `${plural(d.pii_entries, 'personal data entry', 'personal data entries')} masked.` : 'No personal data found.';
    case 'dedup': return d.near_duplicate_of ? 'Same content as another document, linked to it.' : 'No near duplicate.';
    case 'store': return `${plural(d.chunks ?? 0, 'chunk')} saved${d.review_items ? `, ${plural(d.review_items, 'item')} for review` : ''}.`;
    case 'links': return d.resolved || d.unresolved ? `${plural(d.resolved ?? 0, 'link')} to other documents resolved${d.unresolved ? `, ${d.unresolved} not found` : ''}.` : 'No links to other documents.';
    case 'index': return `${plural(d.vectors ?? 0, 'vector')} added${d.rule_index?.rules != null ? `; ${plural(d.rule_index.rules, 'rule card')} in the library` : ''}.`;
    case 'reload': return 'The engine reloaded on the new data.';
    // ---- deleting a document
    case 'request': return d.document ? `${d.document} deleted by ${d.by ?? 'an admin'}${d.copies > 1 ? ` with ${d.copies - 1} format copies` : ''}.` : d.by ? `Requested by ${d.by}${d.note ? `: ${d.note}` : ''}.` : 'Requested.';
    case 'remove_vectors': return `${plural(d.vectors ?? 0, 'vector')} removed.`;
    case 'remove_records': return `${plural(d.chunks ?? 0, 'clause')}, ${plural(d.links ?? 0, 'link')} and ${plural(d.review_items ?? 0, 'review item')} removed.`;
    case 'remove_files': return `${plural(d.files ?? 0, 'stored file')} removed.`;
    case 'rebuild': return `${plural(d.rules_removed ?? 0, 'rule')} no longer stated anywhere; ${plural(d.rules_left ?? 0, 'rule')} left.`;
    // ---- escalation and trust rules
    case 'created': return d.reason ?? 'Escalation raised.';
    case 'queued': return 'Waiting in the admin queue.';
    case 'diff': return Array.isArray(d.changes) ? (d.changes.length ? `${plural(d.changes.length, 'change')}: ${d.changes[0]}` : 'Nothing changed.') : 'Compared.';
    case 'audit': return d.version != null ? `Saved as version ${d.version}.` : 'Written to the audit chain.';
    default: {
      for (const k of ['happened', 'reason', 'note', 'state', 'resolution']) if (typeof d[k] === 'string' && d[k]) return d[k];
      return '';
    }
  }
}

/** What a visit to a stage came to, in one to three plain sentences. The first is the headline. */
export function visitSummary(v: Visit, steps: Step[]): string[] {
  const own = v.steps.map((i) => steps[i]);
  const by = (key: string) => own.find((s) => s.key === key);
  const say = (s?: Step) => (s ? stepSummary(s) : '');
  const lines = (...xs: (string | undefined | false)[]) => xs.filter((x): x is string => !!x);
  switch (v.stage) {
    case 'analyzer': {
      const d = by('analyze')?.detail ?? {};
      const facts: any[] = d.facts ?? [];
      const parts: any[] = d.parts ?? [];
      return lines(
        say(by('analyze')),
        facts.length > 0 && `About the person: ${facts.map((f) => `${String(f.name).replace(/_/g, ' ')} ${f.value}`).join('; ')}.`,
        parts.length > 1 && `It asks ${parts.length} things; each part is answered on its own.`,
        d.as_of && `Answered as of ${d.as_of}${d.date_in_question ? ', the date the question names' : ''}.`,
      );
    }
    case 'retriever': {
      const scope = by('scope');
      return lines(say(by('search_merge')) || say(by('retrieve')), say(by('relevance')), say(by('applies')), scope?.status === 'warn' ? say(scope) : say(by('fetch_versions')));
    }
    case 'synthesizer': {
      const s = by('synthesize');
      return lines(say(s), s?.detail?.answer && `Draft: ${quote(s.detail.answer, 220)}`);
    }
    case 'critic': return lines(say(by('critic_judge')) || say(by('route')), say(by('critic_cross_check')));
    case 'resolver': return lines(say(by('resolve')), say(by('route')));
    case 'output': return lines(say(by('finalize')), say(by('passport')));
    default: return lines(...own.map(say));
  }
}

/** When the next visit goes back to an earlier stage of the same part, the run looped. */
export function goesBack(v: Visit, next?: Visit): boolean {
  return !!next && next.part === v.part && next.number <= v.number && next.stage !== v.stage;
}
