/**
 * Our own layout for the document graph (no graph library).
 *
 *   1. Find connected groups of documents (union-find over the links).
 *   2. Lay each group out alone with a small force simulation (Fruchterman-Reingold: linked nodes attract,
 *      all nodes repel, the movement cools down each round).
 *   3. Pack the groups left to right in rows ("shelf packing"), largest first.
 *   4. Put documents with no links in a plain grid under the groups.
 *
 * Deterministic: the same graph always gives the same picture.
 */
export interface LNode { id: string }
export interface LEdge { source: string; target: string }
export interface Point { x: number; y: number }
export interface Group { id: number; ids: string[]; x: number; y: number; w: number; h: number }
export interface Layout {
  positions: Map<string, Point>;
  groups: Group[];
  unlinked: { x: number; y: number; w: number; h: number; count: number } | null;
  width: number;
  height: number;
}

const EDGE = 64;        // ideal link length
const GAP = 56;         // space between groups
const CELL = 30;        // grid cell for unlinked documents
const PAD = 24;

export function connectedGroups(ids: string[], edges: LEdge[]): string[][] {
  const parent = new Map(ids.map((i) => [i, i]));
  const find = (a: string): string => { let r = a; while (parent.get(r) !== r) r = parent.get(r)!; let c = a; while (parent.get(c) !== r) { const n = parent.get(c)!; parent.set(c, r); c = n; } return r; };
  for (const e of edges) if (parent.has(e.source) && parent.has(e.target)) parent.set(find(e.source), find(e.target));
  const by = new Map<string, string[]>();
  for (const i of ids) { const r = find(i); by.set(r, [...(by.get(r) ?? []), i]); }
  return [...by.values()];
}

function forceLayout(ids: string[], edges: LEdge[]): Map<string, Point> {
  const n = ids.length;
  const idx = new Map(ids.map((id, i) => [id, i]));
  const k = EDGE;
  const radius = (k * Math.sqrt(n)) / 2;
  const pos = ids.map((_, i) => ({ x: radius * Math.cos((2 * Math.PI * i) / n), y: radius * Math.sin((2 * Math.PI * i) / n) }));
  const links = edges.filter((e) => idx.has(e.source) && idx.has(e.target)).map((e) => [idx.get(e.source)!, idx.get(e.target)!] as const);
  let temp = k * 2;
  for (let it = 0; it < 220; it++) {
    const dx = new Array(n).fill(0), dy = new Array(n).fill(0);
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      let vx = pos[i].x - pos[j].x, vy = pos[i].y - pos[j].y;
      let d = Math.hypot(vx, vy);
      if (d < 0.01) { vx = 0.01 * (i + 1); vy = 0.01 * (j + 1); d = Math.hypot(vx, vy); }
      const f = (k * k) / d;
      dx[i] += (vx / d) * f; dy[i] += (vy / d) * f; dx[j] -= (vx / d) * f; dy[j] -= (vy / d) * f;
    }
    for (const [a, b] of links) {
      const vx = pos[a].x - pos[b].x, vy = pos[a].y - pos[b].y;
      const d = Math.max(Math.hypot(vx, vy), 0.01);
      const f = (d * d) / k;
      dx[a] -= (vx / d) * f; dy[a] -= (vy / d) * f; dx[b] += (vx / d) * f; dy[b] += (vy / d) * f;
    }
    for (let i = 0; i < n; i++) {
      const d = Math.max(Math.hypot(dx[i], dy[i]), 0.01);
      const m = Math.min(d, temp);
      pos[i].x += (dx[i] / d) * m; pos[i].y += (dy[i] / d) * m;
    }
    temp *= 0.97;
  }
  const out = new Map<string, Point>();
  ids.forEach((id, i) => out.set(id, pos[i]));
  return out;
}

export function layoutGraph(nodes: LNode[], edges: LEdge[], opts: { width?: number; aspect?: number; showUnlinked?: boolean } = {}): Layout {
  const groupsRaw = connectedGroups(nodes.map((n) => n.id), edges);
  const linked = groupsRaw.filter((g) => g.length > 1).sort((a, b) => b.length - a.length || a[0].localeCompare(b[0]));
  const loose = groupsRaw.filter((g) => g.length === 1).map((g) => g[0]).sort();

  // 1. lay each group out alone, in its own coordinates (0,0 = top left of the group)
  const locals = linked.map((ids) => {
    const local = forceLayout(ids, edges);
    const xs = [...local.values()].map((p) => p.x), ys = [...local.values()].map((p) => p.y);
    const minX = Math.min(...xs), minY = Math.min(...ys);
    const pts = new Map<string, Point>();
    for (const [id, p] of local) pts.set(id, { x: p.x - minX + 16, y: p.y - minY + 16 });
    return { ids, pts, w: Math.max(...xs) - minX + 32, h: Math.max(...ys) - minY + 32 };
  });

  // 2. choose a row width that makes the whole picture about `aspect` times wider than tall
  const area = locals.reduce((a, g) => a + (g.w + GAP) * (g.h + GAP), 0);
  const widest = locals.reduce((a, g) => Math.max(a, g.w), 0);
  const maxW = opts.width ?? Math.max(widest + 2 * PAD, Math.sqrt(area * (opts.aspect ?? 1.8)));

  // 3. shelf packing
  const positions = new Map<string, Point>();
  const groups: Group[] = [];
  let x = PAD, y = PAD, rowH = 0, usedW = 0;
  locals.forEach((g, gi) => {
    if (x + g.w > maxW && x > PAD) { x = PAD; y += rowH + GAP; rowH = 0; }
    for (const [id, p] of g.pts) positions.set(id, { x: x + p.x, y: y + p.y });
    groups.push({ id: gi, ids: g.ids, x, y, w: g.w, h: g.h });
    x += g.w + GAP; rowH = Math.max(rowH, g.h); usedW = Math.max(usedW, x - GAP);
  });
  let bottom = locals.length ? y + rowH : PAD;

  // 4. documents with no links
  let unlinked: Layout['unlinked'] = null;
  if (opts.showUnlinked && loose.length) {
    const top = bottom + (locals.length ? GAP + 28 : 0);
    const cols = Math.max(1, Math.floor((Math.max(maxW, usedW) - 2 * PAD) / CELL));
    loose.forEach((id, i) => positions.set(id, { x: PAD + (i % cols) * CELL + CELL / 2, y: top + Math.floor(i / cols) * CELL + CELL / 2 }));
    const rows = Math.ceil(loose.length / cols);
    unlinked = { x: PAD, y: top - 6, w: Math.min(cols, loose.length) * CELL, h: rows * CELL + 6, count: loose.length };
    bottom = top + rows * CELL;
    usedW = Math.max(usedW, PAD + unlinked.w);
  }
  return { positions, groups, unlinked, width: Math.max(usedW + PAD, 320), height: bottom + PAD };
}