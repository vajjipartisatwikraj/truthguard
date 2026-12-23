import { useEffect, useMemo, useRef, type ReactNode } from 'react';
import { Icon, type IconName } from '@/ui';
import type { StepStatus } from './types';
import { layoutFlow, NODE_H } from './flowLayout';
import s from './PipelineFlow.module.css';

/** `idle` is for diagrams that show the design, not a run: numbered, neutral, no outcome. */
export type NodeState = 'idle' | 'pending' | 'running' | StepStatus;
/** `group` is the key of the agent frame the step belongs to (see `FlowGroup`). */
/** `rounds` is how many times the step has run (a revision runs it again); shown on the node when more than one. */
export interface FlowNode { key: string; title: string; state: NodeState; ms?: number | null; group?: string; rounds?: number }
/** `row` lays the agent's steps out left to right instead of top to bottom. */
export interface FlowGroup { key: string; title: string; note?: string; icon?: IconName; row?: boolean }

const ICON: Partial<Record<NodeState, IconName>> = { ok: 'check', warn: 'alert', fail: 'x', skipped: 'minus' };
const STATE_WORD: Record<NodeState, string> = { idle: '', pending: 'not reached', running: 'running', ok: 'done', warn: 'done with a warning', fail: 'failed', skipped: 'skipped' };

const isDone = (n: FlowNode) => !['idle', 'pending', 'running'].includes(n.state);
const fmtTime = (ms: number) => (ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`);

function StepNode({ node, index, x, y, w, selected, onSelect }: {
  node: FlowNode; index: number; x: number; y: number; w: number; selected: boolean; onSelect: (i: number) => void;
}) {
  const time = node.ms != null && node.state !== 'pending' && node.state !== 'running' ? fmtTime(node.ms) : STATE_WORD[node.state];
  const meta = (node.rounds ?? 1) > 1 ? [`${node.rounds} rounds`, time].filter(Boolean).join(' · ') : time;
  return (
    <button
      type="button" title={node.title}
      className={[s.node, s[node.state], selected ? s.selected : ''].join(' ')}
      style={{ left: x, top: y, width: w, height: NODE_H }}
      onClick={() => onSelect(index)} aria-current={selected ? 'step' : undefined}
    >
      <span className={s.tile} aria-hidden>{index + 1}</span>
      <span className={s.text}>
        <span className={s.title}>{node.title}</span>
        <span className={s.meta}>{meta}</span>
      </span>
      <span className={s.badge} aria-hidden>
        {node.state === 'running' ? <span className={s.arc} /> : ICON[node.state] ? <Icon name={ICON[node.state]!} size={12} strokeWidth={3} /> : null}
      </span>
      {STATE_WORD[node.state] ? <span className="sr-only"> ({STATE_WORD[node.state]})</span> : null}
    </button>
  );
}

export interface FlowDetail { title: string; body: ReactNode; onClose: () => void }

/**
 * The pipeline as a canvas of nodes joined by arrows, read top to bottom.
 * With `groups`, each agent is a frame holding the steps whose `group` matches it; without, every step is a node of its own.
 * An arrow joins each step to the one that ran next; a dashed arrow is a revision (back up) or a later pass (in from the left).
 * The canvas scrolls and follows the selected step. With `detail`, a bar slides in over the right side of the workspace.
 */
export function PipelineFlow({ nodes, selected, onSelect, label, groups, detail, fill, links, linkLabels }: {
  nodes: FlowNode[]; selected: number | null; onSelect: (i: number) => void; label: string; groups?: FlowGroup[]; detail?: FlowDetail | null; fill?: boolean;
  /** The arrows as [from, to] node pairs. Without them each node is joined to the next one. */
  links?: [number, number][];
  /** A word for each arrow in `links` that loops (default: "revise" going back, "skips ahead" coming in from the side). */
  linkLabels?: (string | undefined)[];
}) {
  const columns = useMemo(() => {
    if (!groups) return nodes.map((n, i) => ({ key: n.key, items: [i] }));
    const known = new Set(groups.map((g) => g.key));
    const cols = groups.map((g) => ({ key: g.key, row: g.row, items: nodes.flatMap((n, i) => (n.group === g.key ? [i] : [])) }));
    const stray = nodes.flatMap((n, i) => (!n.group || !known.has(n.group) ? [i] : []));
    return stray.length ? [...cols, { key: '_other', row: false, items: stray }] : cols;
  }, [nodes, groups]);
  const layout = useMemo(() => layoutFlow(nodes.length, columns, !!groups, links), [nodes.length, columns, groups, links]);
  const heads = useMemo(() => new Map([...(groups ?? []), { key: '_other', title: 'Other steps' } as FlowGroup].map((g) => [g.key, g])), [groups]);

  const canvas = useRef<HTMLDivElement>(null);
  const drawer = useRef<HTMLElement>(null);
  const open = !!detail;
  // the bar keeps its last content while it slides out
  const last = useRef<FlowDetail | null>(null);
  if (detail) last.current = detail;
  const shown = detail ?? last.current;
  useEffect(() => { if (drawer.current) drawer.current.inert = !open; }, [open]);

  // keep the selected step in view, clear of the bar; only the canvas scrolls, never the page
  useEffect(() => {
    const c = canvas.current;
    if (!c || selected == null || !layout.pos[selected]) return;
    const { x, y, w } = layout.pos[selected];
    const pad = 48;
    const cover = open ? drawer.current?.offsetWidth ?? 0 : 0;
    const viewW = c.clientWidth - cover;
    const left = x < c.scrollLeft + pad ? x - pad : x + w > c.scrollLeft + viewW - pad ? x + w - viewW + pad : null;
    const top = y < c.scrollTop + pad ? y - pad : y + NODE_H > c.scrollTop + c.clientHeight - pad ? y + NODE_H - c.clientHeight + pad : null;
    if (left == null && top == null) return;
    const reduced = !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    c.scrollTo?.({ left: left ?? c.scrollLeft, top: top ?? c.scrollTop, behavior: reduced ? 'auto' : 'smooth' });
  }, [selected, layout, open]);

  const nodeAt = (i: number, ox: number, oy: number) => (
    <StepNode key={nodes[i].key} node={nodes[i]} index={i} x={layout.pos[i].x - ox} y={layout.pos[i].y - oy} w={layout.pos[i].w} selected={selected === i} onSelect={onSelect} />
  );

  return (
    <div className={[s.workspace, fill ? s.fill : ''].join(' ')}>
      <div className={s.canvas} ref={canvas} role="group" aria-label={label}>
        <div className={s.stage} style={{ width: layout.width, height: layout.height }}>
          {layout.frames.map((f) => {
            if (!layout.framed) return f.items.map((i) => nodeAt(i, 0, 0));
            const g = heads.get(f.key)!;
            const items = f.items.map((i) => nodes[i]);
            const running = items.some((n) => n.state === 'running');
            const finished = items.length > 0 && items.every(isDone);
            const idle = items.length > 0 && items.every((n) => n.state === 'idle');
            const failed = items.some((n) => n.state === 'fail');
            const ms = items.reduce((a, n) => a + (isDone(n) ? n.ms ?? 0 : 0), 0);
            const state = !items.length ? 'empty' : failed ? 'fail' : running ? 'running' : finished ? 'done' : idle ? 'idle' : 'pending';
            const word = { empty: 'not run for this question', fail: 'failed', running: 'running', done: 'done', idle: '', pending: 'not reached' }[state];
            const count = items.length ? `${items.length} ${items.length === 1 ? 'step' : 'steps'}` : '';
            return (
              <section key={f.key} className={s.frame} data-state={state} aria-label={g.title} style={{ left: f.left, top: f.top, width: f.w, height: f.h }}>
                <header className={s.frameHead}>
                  <span className={s.frameName}>
                    {g.icon ? <Icon name={g.icon} size={18} /> : null}
                    <h3 className={s.frameTitle}>{g.title}</h3>
                  </span>
                  {g.note ? <p className={s.frameNote} title={g.note}>{g.note}</p> : null}
                  <span className={s.frameMeta}>{[count, ms ? fmtTime(ms) : '', word].filter(Boolean).join(' · ')}</span>
                </header>
                {f.items.map((i) => nodeAt(i, f.left, f.top))}
              </section>
            );
          })}

          <svg className={s.edges} width={layout.width} height={layout.height} aria-hidden focusable="false">
            {layout.edges.map((e, ei) => {
              const state = isDone(nodes[e.from]) ? 'done' : nodes[e.to].state === 'running' ? 'active' : 'idle';
              const loop = e.kind === 'loopBack' || e.kind === 'loopAhead';
              return (
                <g key={`${e.from}-${e.to}`} className={[s.edge, s[e.kind]].join(' ')} data-state={state}>
                  <path className={s.line} d={e.d} fill="none" />
                  <polygon className={s.arrow} points={e.arrow} />
                  <circle className={s.port} cx={e.start.x} cy={e.start.y} r={3.5} />
                  {loop ? <text className={s.edgeLabel} x={e.mid.x + (e.kind === 'loopBack' ? 8 : -8)} y={e.mid.y} textAnchor={e.kind === 'loopBack' ? 'start' : 'end'} dominantBaseline="middle">{linkLabels?.[ei] ?? (e.kind === 'loopBack' ? 'revise' : 'skips ahead')}</text> : null}
                </g>
              );
            })}
          </svg>
        </div>
      </div>

      <aside className={s.drawer} ref={drawer} data-open={open || undefined} aria-label="Step details" aria-hidden={!open} onKeyDown={(e) => { if (e.key === 'Escape') shown?.onClose(); }}>
        {shown ? (
          <>
            <header className={s.drawerHead}>
              <h3 className={s.drawerTitle}>{shown.title}</h3>
              <button type="button" className={s.close} onClick={shown.onClose} aria-label="Close details"><Icon name="x" size={16} /></button>
            </header>
            <div className={s.drawerBody}>{shown.body}</div>
          </>
        ) : null}
      </aside>
    </div>
  );
}
