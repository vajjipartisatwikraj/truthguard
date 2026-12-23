import { useEffect, useMemo, useRef, useState } from 'react';
import { Icon, type IconName } from '@/ui';
import { fmtMs } from '@/lib/format';
import { StepDetail } from './StepDetail';
import { buildVisits, goesBack, plainTitle, stepSummary, visitStatus, visitSummary, type Visit } from './story';
import { WorkTag } from './WorkTag';
import type { Pipeline, Step, StepStatus } from './types';
import s from './RunStory.module.css';

type State = 'pending' | 'running' | StepStatus;
const WORD: Record<State, string> = { pending: 'Waiting', running: 'Running', ok: 'Done', warn: 'Attention', fail: 'Failed', skipped: 'Skipped' };
const MARK: Partial<Record<State, IconName>> = { warn: 'alert', fail: 'x', skipped: 'minus' };

/**
 * A recorded run as a story: one entry per visit to a stage, in the order the run went, each saying in plain words what
 * came out. A rewrite shows as a later visit to an earlier stage, with "back to" between them. Each entry opens to its
 * steps, and each step to everything that was recorded about it.
 *
 * With `reached`, the story follows a replay: entries not reached yet wait, the one at work says so.
 */
export function RunStory({ steps, pipeline, reached, running = -1, follow = false, label = 'What happened' }: {
  steps: Step[]; pipeline?: Pipeline;
  /** Has step i finished, in the replay? Without it the whole run is shown as finished. */
  reached?: (i: number) => boolean;
  /** The step the replay is working on, or -1. */
  running?: number;
  /** Keep the entry at work in view. */
  follow?: boolean;
  label?: string;
}) {
  const visits = useMemo(() => buildVisits(steps, pipeline), [steps, pipeline]);
  const done = reached ?? (() => true);
  const parts = useMemo(() => {
    const out: { part: number; question?: string; items: { v: Visit; k: number }[] }[] = [];
    visits.forEach((v, k) => {
      let g = out[out.length - 1];
      if (!g || g.part !== v.part) {
        const ask = v.steps.map((i) => steps[i]).find((x) => x.key === 'analyze');
        g = { part: v.part, question: ask?.detail?.search_text, items: [] };
        out.push(g);
      }
      g.items.push({ v, k });
    });
    return out;
  }, [visits, steps]);
  const current = visits.findIndex((v) => v.steps.includes(running));
  const live = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (!follow || !live.current) return;
    const reduced = !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    live.current.scrollIntoView?.({ block: 'nearest', behavior: reduced ? 'auto' : 'smooth' });
  }, [follow, current]);

  const entry = (v: Visit, k: number) => {
    const settled = v.steps.filter(done);
    const atWork = v.steps.includes(running) && !done(running);
    const state: State = atWork || (settled.length > 0 && settled.length < v.steps.length) ? 'running' : settled.length ? visitStatus(settled.map((i) => steps[i])) : 'pending';
    const shown = { ...v, steps: settled };
    const lines = settled.length ? visitSummary(shown, steps) : [];
    const sentBack = settled.some((i) => ['route', 'critic_judge'].includes(steps[i].key) && steps[i].detail?.route === 'revise');
    const word = sentBack ? 'Sent back' : WORD[state];
    const ms = settled.reduce((a, i) => a + (steps[i].duration_ms ?? 0), 0);
    const next = visits[k + 1];
    const loop = goesBack(v, next) && next.steps.some(done);
    return (
      <li key={k} className={s.entry} data-state={state} aria-current={k === current ? 'step' : undefined} ref={k === current ? live : undefined}>
        <span className={s.marker} aria-hidden>{MARK[state] ? <Icon name={MARK[state]!} size={14} strokeWidth={2.5} /> : v.number}</span>
        <div className={s.body}>
          <div className={s.head}>
            <h4 className={s.title}>
              {v.title}
              {v.round > 1 ? <span className={s.round}>round {v.round}</span> : null}
            </h4>
            <span className={s.meta}>{[word, ms && state !== 'pending' ? fmtMs(ms) : ''].filter(Boolean).join(' · ')}</span>
          </div>
          {state === 'pending' ? null : lines.length ? (
            <div className={s.lines}>{lines.map((l, i) => <p key={i} className={i === 0 ? s.lead : s.line}>{l}</p>)}</div>
          ) : state === 'running' ? <p className={s.line}>Working on it…</p> : null}
          {settled.length ? <StepList ids={settled} steps={steps} pipeline={pipeline} /> : null}
          {loop ? <p className={s.loop}><Icon name="repeat" size={14} />Back to {next.title}</p> : null}
        </div>
      </li>
    );
  };

  return (
    <div className={s.story} aria-label={label} role="group">
      {parts.map((g) => (
        <section key={g.part} className={s.part} aria-label={parts.length > 1 ? `Part ${g.part}` : undefined}>
          {parts.length > 1 ? <h3 className={s.partHead}>Part {g.part}{g.question ? <span className={s.partQ}>{g.question}</span> : null}</h3> : null}
          <ol className={s.list}>{g.items.map(({ v, k }) => entry(v, k))}</ol>
        </section>
      ))}
    </div>
  );
}

/** The steps of one visit; each opens to its full record. */
function StepList({ ids, steps, pipeline }: { ids: number[]; steps: Step[]; pipeline?: Pipeline }) {
  const [open, setOpen] = useState<number | null>(null);
  const label = ids.length === 1 ? 'How it did it' : `How it did it: ${ids.length} steps`;
  return (
    <details className={s.how}>
      <summary className={s.howSum}><Icon name="chevron-right" size={14} />{label}</summary>
      <ul className={s.steps} role="list">
        {ids.map((i) => {
          const st = steps[i];
          const info = pipeline?.steps.find((x) => x.key === st.key);
          const isOpen = open === i;
          return (
            <li key={i} className={s.step} data-status={st.status}>
              <button type="button" className={s.stepRow} aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : i)}>
                <span className={s.stepMain}>
                  <span className={s.stepTitle}>{plainTitle(st)}</span>
                  <span className={s.stepSay}>{stepSummary(st)}</span>
                </span>
                <span className={s.stepSide}>
                  {info?.by ? <WorkTag by={info.by} /> : null}
                  {st.duration_ms != null ? <span className={s.stepMs}>{fmtMs(st.duration_ms)}</span> : null}
                  <Icon name={isOpen ? 'chevron-up' : 'chevron-down'} size={14} />
                </span>
              </button>
              {isOpen ? <div className={s.stepDetail}><StepDetail step={st} info={info} bare /></div> : null}
            </li>
          );
        })}
      </ul>
    </details>
  );
}
