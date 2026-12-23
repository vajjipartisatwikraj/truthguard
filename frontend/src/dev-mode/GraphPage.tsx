import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { useAuth } from '@/auth/AuthProvider';
import { Button, Checkbox, ErrorState, Field, FigureStrip, IconButton, KeyValue, LoadingBlock, PageHeader, Panel, SegmentedControl, Stack, TextField } from '@/ui';
import { docType, fmtDate } from '@/lib/format';
import { layoutGraph } from './graphLayout';
import type { Graph, GraphEdge, GraphNode } from './types';
import s from './GraphPage.module.css';

const TYPES = ['DIRECTIVE', 'POLICY', 'AMENDMENT', 'CIRCULAR', 'NOTICE', 'FAQ'];
const LETTER: Record<string, string> = { DIRECTIVE: 'D', POLICY: 'P', AMENDMENT: 'A', CIRCULAR: 'C', NOTICE: 'N', FAQ: 'F' };
const LINKS: { id: string; label: string; verb: string; meaning: string }[] = [
  { id: 'replaces', label: 'Replaces', verb: 'replaces', meaning: 'The newer document replaces the older one.' },
  { id: 'amends', label: 'Amends', verb: 'amends', meaning: 'Changes one clause of the other document.' },
  { id: 'withdraws', label: 'Withdraws', verb: 'withdraws', meaning: 'Cancels the rule with no replacement.' },
  { id: 'temporarily_overrides', label: 'Temporarily overrides', verb: 'temporarily overrides', meaning: 'Replaces the rule between two dates.' },
  { id: 'inferred_next_version', label: 'Probably next version', verb: 'may be the next version of', meaning: 'A guess from the titles; the text does not say so.' },
  { id: 'conflicts_with', label: 'Conflicts with', verb: 'conflicts with', meaning: 'States a different value for the same rule, and no link orders the two.' },
];
const VERB = Object.fromEntries(LINKS.map((l) => [l.id, l.verb]));
const REFERENCE_DATE = '2025-06-30';
const edgeKey = (e: GraphEdge) => `${e.source}|${e.target}|${e.type}`;
const name = (n?: GraphNode) => n?.doc_id ?? n?.title ?? 'a document';

type Pick = { kind: 'node'; id: string } | { kind: 'edge'; key: string } | null;
interface Hover { pick: NonNullable<Pick>; x: number; y: number }

export function GraphPage() {
  const { me } = useAuth();
  const q = useQuery({ queryKey: ['dev-graph'], queryFn: () => api.get<Graph>('/api/dev/graph'), staleTime: 60_000 });
  const [types, setTypes] = useState<string[]>(TYPES);
  const [linkTypes, setLinkTypes] = useState<string[]>(LINKS.map((l) => l.id));
  const [showLoose, setShowLoose] = useState(false);
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState<Pick>(null);
  const [focus, setFocus] = useState<{ id: string; depth: 1 | 2 } | null>(null);
  const [asOf, setAsOf] = useState(REFERENCE_DATE);

  const graph = q.data;
  const byId = useMemo(() => new Map(graph?.nodes.map((n) => [n.id, n]) ?? []), [graph]);

  const view = useMemo(() => {
    if (!graph) return null;
    const keep = new Set(graph.nodes.filter((n) => !n.doc_type || types.includes(n.doc_type)).map((n) => n.id));
    let edges = graph.edges.filter((e) => keep.has(e.source) && keep.has(e.target) && linkTypes.includes(e.type));
    if (focus) {                                              // only the chosen document and what is connected to it, one or two steps out
      const near = new Set([focus.id]);
      for (let d = 0; d < focus.depth; d++) for (const e of edges) { if (near.has(e.source)) near.add(e.target); if (near.has(e.target)) near.add(e.source); }
      for (const id of [...keep]) if (!near.has(id)) keep.delete(id);
      edges = edges.filter((e) => keep.has(e.source) && keep.has(e.target));
    }
    const nodes = graph.nodes.filter((n) => keep.has(n.id));
    return { nodes, edges, layout: layoutGraph(nodes, edges, { showUnlinked: showLoose && !focus }) };
  }, [graph, types, linkTypes, showLoose, focus]);

  const matches = useMemo(() => {
    const t = search.trim().toLowerCase();
    if (t.length < 2 || !graph) return [];
    return graph.nodes.filter((n) => `${n.doc_id ?? ''} ${n.title}`.toLowerCase().includes(t)).slice(0, 8);
  }, [graph, search]);

  if (q.isLoading) return <LoadingBlock label="Loading the graph" />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const st = graph!.stats;
  const edgeTypes = st.edge_types ?? {};
  const selNode = selected?.kind === 'node' ? byId.get(selected.id) ?? null : null;
  const selEdge = selected?.kind === 'edge' ? graph!.edges.find((e) => edgeKey(e) === selected.key) ?? null : null;
  const pickNode = (id: string) => { setSelected({ kind: 'node', id }); setSearch(''); if (!showLoose && !graph!.edges.some((e) => e.source === id || e.target === id)) setShowLoose(true); };

  return (
    <>
      <PageHeader title="Knowledge graph" description="Documents are points. A line is a relation: one document replaces, amends, withdraws or overrides another, or two documents disagree and nothing orders them. Hover for the detail, drag to rearrange, click to pin." />
      <Stack gap={6}>
        <FigureStrip items={[
          { label: 'Documents', value: st.nodes }, { label: 'With a relation', value: st.linked_documents ?? 0 }, { label: 'No relation', value: st.isolated_documents ?? 0 },
          { label: 'Relations', value: st.edges, note: Object.entries(edgeTypes).map(([k, v]) => `${v} ${k.replace(/_/g, ' ')}`).join(', ') },
        ]} />
        <Panel flush>
          <div className={s.toolbar}>
            <div className={s.search}>
              <TextField type="search" aria-label="Find a document" placeholder="Find a document by id or title" value={search} onChange={(e) => setSearch(e.target.value)} />
              {matches.length ? (
                <ul className={s.results} role="listbox" aria-label="Matching documents">
                  {matches.map((m) => <li key={m.id} role="option" aria-selected={selected?.kind === 'node' && m.id === selected.id}><button type="button" onClick={() => pickNode(m.id)}><strong>{m.doc_id}</strong><span>{m.title}</span></button></li>)}
                </ul>
              ) : null}
            </div>
            <div className={s.asOf}><Field label="Show as of"><TextField type="date" value={asOf} onChange={(e) => setAsOf(e.target.value || REFERENCE_DATE)} /></Field></div>
            <fieldset className={s.types}>
              <legend className="sr-only">Document types shown</legend>
              {TYPES.map((t) => <Checkbox key={t} label={docType(t)} checked={types.includes(t)} onChange={(on) => setTypes(on ? [...types, t] : types.filter((x) => x !== t))} />)}
            </fieldset>
            <fieldset className={s.types}>
              <legend className="sr-only">Relations shown</legend>
              {LINKS.map((l) => <Checkbox key={l.id} label={`${l.label}${edgeTypes[l.id] ? ` (${edgeTypes[l.id]})` : ''}`} checked={linkTypes.includes(l.id)} onChange={(on) => setLinkTypes(on ? [...linkTypes, l.id] : linkTypes.filter((x) => x !== l.id))} />)}
            </fieldset>
            <Checkbox label={`Show ${st.isolated_documents ?? 0} documents with no relation`} checked={showLoose && !focus} disabled={!!focus} onChange={setShowLoose} />
          </div>
          {focus ? (
            <div className={s.focusBar}>
              <span>Showing {name(byId.get(focus.id))} and what is connected to it.</span>
              <SegmentedControl label="Steps out" value={String(focus.depth)} onChange={(v) => setFocus({ id: focus.id, depth: Number(v) as 1 | 2 })} options={[{ value: '1', label: '1 step' }, { value: '2', label: '2 steps' }]} />
              <Button size="sm" variant="ghost" icon="x" onClick={() => setFocus(null)}>Show everything</Button>
            </div>
          ) : null}
          {view ? <GraphCanvas key={focus ? `${focus.id}-${focus.depth}` : 'all'} nodes={view.nodes} edges={view.edges} layout={view.layout} byId={byId} asOf={asOf}
                               selected={selected} onSelect={setSelected} /> : null}
          <Legend />
        </Panel>

        {selNode ? (
          <Panel title={name(selNode)} description={selNode.title} actions={<><Button size="sm" icon="network" onClick={() => setFocus({ id: selNode.id, depth: 1 })}>Show only its relations</Button><IconButton icon="x" label="Clear selection" size="sm" onClick={() => setSelected(null)} /></>}>
            <Stack gap={4}>
              <KeyValue columns={2} items={[
                { label: 'Type', value: docType(selNode.doc_type) }, { label: 'Authority level', value: selNode.authority ?? 'unknown' },
                { label: 'Effective', value: fmtDate(selNode.effective_date) }, { label: 'Expires', value: selNode.expiry_date ? fmtDate(selNode.expiry_date) : 'no expiry' },
                { label: 'Status', value: selNode.status ?? 'unknown' }, { label: 'Version', value: selNode.version ?? 'unknown' },
                { label: 'Rules it states', value: selNode.rules.length ? selNode.rules.join('; ') + (selNode.n_rules > selNode.rules.length ? `; and ${selNode.n_rules - selNode.rules.length} more` : '') : 'none found' },
              ]} />
              <Relations id={selNode.id} edges={graph!.edges} byId={byId} onEdge={(k) => setSelected({ kind: 'edge', key: k })} onNode={pickNode} />
              {me && me.role !== 'end_user' ? <p><Link to={`/documents/${selNode.id}`}>Open the document page</Link></p> : null}
            </Stack>
          </Panel>
        ) : null}
        {selEdge ? <EdgePanel e={selEdge} byId={byId} onClose={() => setSelected(null)} onNode={pickNode} /> : null}
      </Stack>
    </>
  );
}

function Relations({ id, edges, byId, onEdge, onNode }: { id: string; edges: GraphEdge[]; byId: Map<string, GraphNode>; onEdge: (k: string) => void; onNode: (id: string) => void }) {
  const mine = edges.filter((e) => e.source === id || e.target === id);
  if (!mine.length) return <p className={s.dim}>No relation to other documents.</p>;
  return (
    <ul className={s.neigh} role="list">
      {mine.map((e) => {
        const out = e.source === id;
        const other = byId.get(out ? e.target : e.source);
        return (
          <li key={edgeKey(e)}>
            {e.type === 'conflicts_with' ? <>This document <button type="button" className={s.linkBtn} onClick={() => onEdge(edgeKey(e))}>conflicts with</button> </> : out ? <>This document <button type="button" className={s.linkBtn} onClick={() => onEdge(edgeKey(e))}>{VERB[e.type]}</button> </> : null}
            <button type="button" className={s.linkBtn} onClick={() => onNode(other!.id)}>{name(other)}</button>
            {!out && e.type !== 'conflicts_with' ? <> <button type="button" className={s.linkBtn} onClick={() => onEdge(edgeKey(e))}>{VERB[e.type]}</button> this document</> : null}
            {!e.explicit && e.type !== 'conflicts_with' ? <span className={s.dim}> (inferred)</span> : null}
          </li>
        );
      })}
    </ul>
  );
}

/** Everything known about one relation: what it says, where it says it, and what it touches. */
function EdgePanel({ e, byId, onClose, onNode }: { e: GraphEdge; byId: Map<string, GraphNode>; onClose: () => void; onNode: (id: string) => void }) {
  const a = byId.get(e.source), b = byId.get(e.target);
  const meta = LINKS.find((l) => l.id === e.type);
  return (
    <Panel title={e.type === 'conflicts_with' ? `${name(a)} and ${name(b)} conflict` : `${name(a)} ${VERB[e.type] ?? e.type} ${name(b)}`} description={meta?.meaning} actions={<IconButton icon="x" label="Clear selection" size="sm" onClick={onClose} />}>
      <Stack gap={4}>
        <KeyValue columns={2} items={[
          { label: 'Relation', value: meta?.label ?? e.type }, { label: 'How it is known', value: e.type === 'conflicts_with' ? 'Computed: different values for the same rule, no link between the two' : e.explicit ? 'Stated in the document text' : 'Inferred, the text does not say it' },
          ...(e.confidence != null ? [{ label: 'Confidence', value: `${Math.round(e.confidence * 100)}%` }] : []),
          ...(e.clauses ? [{ label: 'Clauses touched', value: e.clauses }] : []),
          { label: e.type === 'conflicts_with' ? 'First document' : 'From', value: <button type="button" className={s.linkBtn} onClick={() => a && onNode(a.id)}>{name(a)}</button> },
          { label: e.type === 'conflicts_with' ? 'Second document' : 'To', value: <button type="button" className={s.linkBtn} onClick={() => b && onNode(b.id)}>{name(b)}</button> },
          ...(e.type !== 'conflicts_with' && a ? [{ label: 'Takes effect', value: fmtDate(a.effective_date) }] : []),
        ]} />
        {e.evidence ? <blockquote className={s.quote}>“{e.evidence}”</blockquote> : null}
        {e.rules.length ? (
          <ul className={s.neigh} role="list">
            {e.rules.map((r, i) => <li key={i}>{r.rule}: {Object.entries(r.values).map(([id, v]) => `${name(byId.get(id))} says ${v}`).join(', ')}</li>)}
          </ul>
        ) : null}
      </Stack>
    </Panel>
  );
}

function Legend() {
  return (
    <div className={s.legend}>
      <ul role="list" className={s.legendList} aria-label="Document types">
        {TYPES.map((t) => <li key={t}><span className={`${s.chip} ${s['t_' + t]}`}>{LETTER[t]}</span>{docType(t)}</li>)}
      </ul>
      <ul role="list" className={s.legendList} aria-label="Relation types">
        {LINKS.map((l) => <li key={l.id}><svg width="30" height="8" aria-hidden><line x1="0" y1="4" x2="30" y2="4" className={`${s.edge} ${s['e_' + l.id]}`} /></svg>{l.label}</li>)}
      </ul>
    </div>
  );
}

interface CanvasProps {
  nodes: GraphNode[]; edges: GraphEdge[]; layout: ReturnType<typeof layoutGraph>; byId: Map<string, GraphNode>; asOf: string;
  selected: Pick; onSelect: (p: Pick) => void;
}

function GraphCanvas({ nodes, edges, layout, byId, asOf, selected, onSelect }: CanvasProps) {
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const [height, setHeight] = useState(480);
  const [moved, setMoved] = useState<Record<string, { x: number; y: number }>>({});
  const [hover, setHover] = useState<Hover | null>(null);
  const pan = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const dragging = useRef<{ id: string; moved: boolean } | null>(null);

  const fit = useCallback(() => {
    const w = box.current?.clientWidth ?? 800;
    const kw = Math.min(1.2, w / layout.width);
    const max = Math.min(window.innerHeight * 0.68, 640);
    const h = Math.round(Math.max(240, Math.min(layout.height * kw + 24, max)));
    setHeight(h);
    setView({ k: Math.min(kw, (h - 16) / layout.height), x: (w - layout.width * Math.min(kw, (h - 16) / layout.height)) / 2, y: 8 });
  }, [layout]);
  useEffect(fit, [fit]);

  const posOf = (id: string) => moved[id] ?? layout.positions.get(id);
  const zoom = (f: number, cx?: number, cy?: number) => setView((v) => {
    const k = Math.min(3, Math.max(0.2, v.k * f));
    const w = box.current?.clientWidth ?? 0, h = box.current?.clientHeight ?? 0;
    const px = cx ?? w / 2, py = cy ?? h / 2;
    return { k, x: px - ((px - v.x) / v.k) * k, y: py - ((py - v.y) / v.k) * k };
  });
  const toGraph = (clientX: number, clientY: number) => {
    const r = box.current!.getBoundingClientRect();
    return { x: (clientX - r.left - view.x) / view.k, y: (clientY - r.top - view.y) / view.k };
  };
  const local = (e: { clientX: number; clientY: number }) => { const r = box.current!.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };

  const onDown = (e: RPointerEvent) => { pan.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }; (e.currentTarget as Element).setPointerCapture(e.pointerId); };
  const onMove = (e: RPointerEvent) => {
    if (dragging.current) { const g = toGraph(e.clientX, e.clientY); dragging.current.moved = true; setMoved((m) => ({ ...m, [dragging.current!.id]: g })); return; }
    const d = pan.current;
    if (d) setView((v) => ({ ...v, x: d.vx + e.clientX - d.x, y: d.vy + e.clientY - d.y }));
  };
  const onUp = () => { pan.current = null; setTimeout(() => { dragging.current = null; }, 0); };
  const onWheel = (e: React.WheelEvent) => {
    if (!(e.ctrlKey || e.metaKey)) return;                    // plain scrolling still scrolls the page
    e.preventDefault();
    const p = local(e);
    zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, p.x, p.y);
  };

  const nodeInForce = (n?: GraphNode) => !!n && !(n.effective_date && n.effective_date > asOf) && !(n.expiry_date && n.expiry_date < asOf);
  const edgeInForce = (e: GraphEdge) => nodeInForce(byId.get(e.source)) && (e.type === 'conflicts_with' ? nodeInForce(byId.get(e.target)) : true);

  const active = hover?.pick ?? selected;
  const near = useMemo(() => {
    if (!active) return null;
    const set = new Set<string>();
    if (active.kind === 'node') { set.add(active.id); for (const e of edges) { if (e.source === active.id) set.add(e.target); if (e.target === active.id) set.add(e.source); } }
    else { const e = edges.find((x) => edgeKey(x) === active.key); if (e) { set.add(e.source); set.add(e.target); } }
    return set;
  }, [active, edges]);
  const linkedIds = useMemo(() => new Set(edges.flatMap((e) => [e.source, e.target])), [edges]);
  const showLabels = view.k >= 0.7;

  const tip = hover && (hover.pick.kind === 'node' ? <NodeTip n={byId.get(hover.pick.id)} asOf={asOf} inForce={nodeInForce(byId.get(hover.pick.id))} /> :
    (() => { const e = edges.find((x) => edgeKey(x) === (hover.pick as { key: string }).key); return e ? <EdgeTip e={e} byId={byId} inForce={edgeInForce(e)} /> : null; })());
  const enter = (pick: NonNullable<Pick>) => (e: RPointerEvent) => setHover({ pick, ...local(e) });

  return (
    <div className={s.stage}>
      <div ref={box} className={s.canvas} style={{ height }} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp} onWheel={onWheel}>
        <svg className={s.svg} role="group" aria-label="Document graph. Use the document finder to select a document by keyboard.">
          <defs>
            {LINKS.filter((l) => l.id !== 'conflicts_with').map((l) => <marker key={l.id} id={`arrow-${l.id}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 1L9 5L0 9z" className={`${s.arrow} ${s['a_' + l.id]}`} /></marker>)}
          </defs>
          <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
            {layout.unlinked ? <text x={layout.unlinked.x} y={layout.unlinked.y - 8} className={s.groupLabel}>Documents with no relation ({layout.unlinked.count})</text> : null}
            {edges.map((e) => {
              const a = posOf(e.source), b = posOf(e.target);
              if (!a || !b) return null;
              const d = Math.hypot(b.x - a.x, b.y - a.y) || 1, r = 12, key = edgeKey(e);
              const conflict = e.type === 'conflicts_with';
              const coords = { x1: a.x + ((b.x - a.x) / d) * r, y1: a.y + ((b.y - a.y) / d) * r, x2: b.x - ((b.x - a.x) / d) * (r + (conflict ? 0 : 3)), y2: b.y - ((b.y - a.y) / d) * (r + (conflict ? 0 : 3)) };
              const chosen = (active?.kind === 'edge' && active.key === key) || (active?.kind === 'node' && (e.source === active.id || e.target === active.id));
              const dim = (near && !chosen) || !edgeInForce(e);
              return (
                <g key={key} className={`${dim ? s.faded : ''} ${chosen ? s.chosen : ''}`}>
                  <line {...coords} className={`${s.edge} ${s['e_' + e.type]}`} markerEnd={conflict ? undefined : `url(#arrow-${e.type})`} />
                  <line {...coords} className={s.hit} onPointerDown={(ev) => ev.stopPropagation()} onPointerEnter={enter({ kind: 'edge', key })} onPointerMove={enter({ kind: 'edge', key })}
                        onPointerLeave={() => setHover(null)} onClick={() => onSelect({ kind: 'edge', key })} />
                </g>
              );
            })}
            {nodes.map((n) => {
              const p = posOf(n.id);
              if (!p) return null;
              const linked = linkedIds.has(n.id);
              const dim = (near && !near.has(n.id)) || !nodeInForce(n);
              const picked = selected?.kind === 'node' && selected.id === n.id;
              return (
                <g key={n.id} transform={`translate(${p.x} ${p.y})`} className={`${s.node} ${dim ? s.faded : ''} ${picked ? s.picked : ''}`}
                   role="button" aria-label={`${n.doc_id ?? n.title}, ${docType(n.doc_type)}`} tabIndex={linked ? 0 : -1}
                   onPointerDown={(e) => { e.stopPropagation(); dragging.current = { id: n.id, moved: false }; (e.currentTarget as Element).setPointerCapture(e.pointerId); }}
                   onPointerEnter={enter({ kind: 'node', id: n.id })} onPointerMove={(e) => { if (!dragging.current) enter({ kind: 'node', id: n.id })(e); else onMove(e); }}
                   onPointerLeave={() => setHover(null)} onPointerUp={onUp}
                   onClick={() => { if (!dragging.current?.moved) onSelect(picked ? null : { kind: 'node', id: n.id }); }}
                   onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect({ kind: 'node', id: n.id }); } }}>
                  <circle r={linked ? 11 : 9} className={`${s.dot} ${s['t_' + n.doc_type]}`} />
                  <text className={s.letter} textAnchor="middle" dy="0.35em">{LETTER[n.doc_type ?? ''] ?? '?'}</text>
                  {linked && showLabels ? <text className={s.nodeLabel} y={25} textAnchor="middle">{n.doc_id}</text> : null}
                </g>
              );
            })}
          </g>
        </svg>
        {tip && hover ? <div className={s.tip} style={{ left: Math.min(hover.x + 14, (box.current?.clientWidth ?? 600) - 280), top: hover.y + 14 }} role="tooltip">{tip}</div> : null}
      </div>
      <div className={s.zoom} role="group" aria-label="Zoom">
        <IconButton icon="plus" label="Zoom in" variant="secondary" size="sm" onClick={() => zoom(1.25)} />
        <IconButton icon="minus" label="Zoom out" variant="secondary" size="sm" onClick={() => zoom(0.8)} />
        <IconButton icon="expand" label="Fit to screen and reset positions" variant="secondary" size="sm" onClick={() => { setMoved({}); fit(); }} />
      </div>
    </div>
  );
}

function NodeTip({ n, asOf, inForce }: { n?: GraphNode; asOf: string; inForce: boolean }) {
  if (!n) return null;
  return (
    <>
      <strong>{name(n)}</strong>
      <span>{docType(n.doc_type)} · authority {n.authority ?? '?'} · {n.status ?? 'status unknown'}</span>
      <span>Effective {fmtDate(n.effective_date)}{n.expiry_date ? `, expires ${fmtDate(n.expiry_date)}` : ''}</span>
      <span>{n.degree} relation{n.degree === 1 ? '' : 's'} · states {n.n_rules} rule{n.n_rules === 1 ? '' : 's'}</span>
      {!inForce ? <span className={s.tipWarn}>Not in force on {fmtDate(asOf)}</span> : null}
      <span className={s.tipHint}>Click to pin. Drag to move.</span>
    </>
  );
}

function EdgeTip({ e, byId, inForce }: { e: GraphEdge; byId: Map<string, GraphNode>; inForce: boolean }) {
  const a = byId.get(e.source), b = byId.get(e.target);
  const meta = LINKS.find((l) => l.id === e.type);
  return (
    <>
      <strong>{e.type === 'conflicts_with' ? `${name(a)} conflicts with ${name(b)}` : `${name(a)} ${VERB[e.type] ?? e.type} ${name(b)}`}</strong>
      <span>{meta?.meaning}</span>
      <span>{e.type === 'conflicts_with' ? 'Computed from the rules both state' : e.explicit ? 'Stated in the document' : 'Inferred'}{e.confidence != null ? ` · ${Math.round(e.confidence * 100)}% sure` : ''}{e.clauses ? ` · clauses ${e.clauses}` : ''}</span>
      {e.evidence ? <span className={s.tipQuote}>“{e.evidence.slice(0, 140)}{e.evidence.length > 140 ? '…' : ''}”</span> : null}
      {e.rules[0] ? <span>{e.rules[0].rule}: {Object.entries(e.rules[0].values).map(([id, v]) => `${name(byId.get(id))} ${v}`).join(' vs ')}</span> : null}
      {!inForce ? <span className={s.tipWarn}>Not in force on the chosen date</span> : null}
      <span className={s.tipHint}>Click to pin the full detail.</span>
    </>
  );
}
