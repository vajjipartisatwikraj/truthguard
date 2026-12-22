/**
 * Layout for the workflow canvas. Pure, so it can be tested without a browser.
 *
 * Agents are frames stacked top to bottom in one column, centred. The steps of an agent are stacked inside its frame,
 * or laid out left to right when the agent is marked `row` (the Critic, which has the most steps).
 * Without groups every step is a node of its own in the same column. Sizes are pixels because positions are computed, not styled.
 */
export const NODE_W = 248;
export const NODE_W_ROW = 216;
export const NODE_H = 72;
export const GAP_X = 44;
export const GAP_Y = 26;
export const PER_ROW = 6;
export const FRAME_PAD = 24;
export const FRAME_HEAD = 100;
export const FRAME_GAP = 60;
export const MARGIN = 28;
/** Room kept beside the column for an arrow that goes back (a revision) or skips ahead (a later pass). */
export const LOOP_ROOM = 112;
const LOOP_BEND = 92;

export interface Pt { x: number; y: number }
export interface Box extends Pt { w: number }
export interface FrameBox { key: string; left: number; top: number; w: number; h: number; items: number[] }
/**
 * down: to the step below in the same frame, or from one agent to the next (frame edge to frame edge).
 * right: to the next step in a row. wrap: a row continues on the line below.
 * loopBack: the draft goes back to an earlier agent. loopAhead: a later pass enters an agent partway in.
 */
export type EdgeKind = 'down' | 'right' | 'wrap' | 'loopBack' | 'loopAhead';
export interface EdgeGeom { from: number; to: number; d: string; kind: EdgeKind; start: Pt; end: Pt; arrow: string; mid: Pt }
export interface FlowLayout { width: number; height: number; frames: FrameBox[]; pos: Box[]; framed: boolean; edges: EdgeGeom[] }
export interface FlowColumn { key: string; items: number[]; row?: boolean }

/** Three points of a small arrowhead whose tip is `tip`, pointing along (dx, dy). */
function arrowhead(tip: Pt, dx: number, dy: number): string {
  const len = 8, half = 4.5;
  const bx = tip.x - dx * len, by = tip.y - dy * len;
  return `${tip.x},${tip.y} ${bx - dy * half},${by + dx * half} ${bx + dy * half},${by - dx * half}`;
}

/**
 * `columns` lists, for each frame, the indexes of the nodes it holds. `links` are the arrows, as [from, to] node pairs;
 * without them each node is joined to the next one.
 */
export function layoutFlow(count: number, columns: FlowColumn[], framed: boolean, links?: [number, number][]): FlowLayout {
  const col: number[] = Array.from({ length: count }, () => 0);
  const rank: number[] = Array.from({ length: count }, () => 0);
  columns.forEach((c, ci) => c.items.forEach((idx, k) => { col[idx] = ci; rank[idx] = k; }));
  const perRow = (ci: number) => (framed && columns[ci].row ? PER_ROW : 1);

  const pairs: [number, number][] = links ?? Array.from({ length: Math.max(count - 1, 0) }, (_, i) => [i, i + 1] as [number, number]);

  // which arrows leave the column decides how much room the sides need
  const kinds: EdgeKind[] = pairs.map(([i, j]) => {
    const a = col[i], b = col[j];
    if (a === b) {
      const n = perRow(a);
      if (rank[j] < rank[i]) return 'loopBack';
      if (rank[j] !== rank[i] + 1) return 'loopAhead';
      return n === 1 ? 'down' : Math.floor(rank[i] / n) === Math.floor(rank[j] / n) ? 'right' : 'wrap';
    }
    if (b < a) return 'loopBack';
    return b === a + 1 && rank[j] === 0 ? 'down' : 'loopAhead';
  });
  const roomLeft = kinds.includes('loopAhead') ? LOOP_ROOM : 0;
  const roomRight = kinds.includes('loopBack') ? LOOP_ROOM : 0;

  // size of each frame
  const dims = columns.map((c, ci) => {
    const n = perRow(ci);
    const nw = framed && c.row ? NODE_W_ROW : NODE_W;
    const across = Math.min(Math.max(c.items.length, 1), n);
    const rows = Math.ceil(c.items.length / n);
    const innerW = across * nw + (across - 1) * GAP_X;
    const stack = rows ? rows * NODE_H + (rows - 1) * GAP_Y : 0;
    return { n, nw, w: framed ? innerW + FRAME_PAD * 2 : nw, h: framed ? FRAME_HEAD + stack + (rows ? FRAME_PAD : 0) : stack };
  });
  const widest = Math.max(...dims.map((d) => d.w), NODE_W);
  const base = MARGIN + roomLeft;
  const centre = base + widest / 2;

  const pos: Box[] = Array.from({ length: count }, () => ({ x: 0, y: 0, w: NODE_W }));
  const frames: FrameBox[] = [];
  let y = MARGIN;
  columns.forEach((c, ci) => {
    const d = dims[ci];
    const left = centre - d.w / 2;
    c.items.forEach((idx, k) => {
      pos[idx] = {
        x: left + (framed ? FRAME_PAD : 0) + (k % d.n) * (d.nw + GAP_X),
        y: y + (framed ? FRAME_HEAD : 0) + Math.floor(k / d.n) * (NODE_H + GAP_Y),
        w: d.nw,
      };
    });
    frames.push({ key: c.key, left, top: y, w: d.w, h: d.h, items: c.items });
    y += d.h + (framed ? FRAME_GAP : GAP_Y);
  });
  const bottom = y - (framed ? FRAME_GAP : GAP_Y);

  const edges: EdgeGeom[] = [];
  pairs.forEach(([i, j], e) => {
    const a = pos[i], b = pos[j];
    const kind = kinds[e];
    let start: Pt, end: Pt, d: string, arrow: string, mid: Pt;
    if (kind === 'down') {
      const between = framed && col[i] !== col[j];
      const x = between ? centre : a.x + a.w / 2;
      start = { x, y: between ? frames[col[i]].top + frames[col[i]].h : a.y + NODE_H };
      end = { x, y: between ? frames[col[j]].top : b.y };
      d = `M${start.x},${start.y} L${end.x},${end.y}`; arrow = arrowhead(end, 0, 1); mid = { x, y: (start.y + end.y) / 2 };
    } else if (kind === 'right') {
      start = { x: a.x + a.w, y: a.y + NODE_H / 2 };
      end = { x: b.x, y: b.y + NODE_H / 2 };
      d = `M${start.x},${start.y} L${end.x},${end.y}`; arrow = arrowhead(end, 1, 0); mid = { x: (start.x + end.x) / 2, y: start.y };
    } else if (kind === 'wrap') {
      start = { x: a.x + a.w / 2, y: a.y + NODE_H };
      end = { x: b.x + b.w / 2, y: b.y };
      const turn = start.y + GAP_Y / 2;
      d = `M${start.x},${start.y} V${turn} H${end.x} V${end.y}`; arrow = arrowhead(end, 0, 1); mid = { x: (start.x + end.x) / 2, y: turn };
    } else if (kind === 'loopBack') {
      start = { x: a.x + a.w, y: a.y + NODE_H / 2 };
      end = { x: b.x + b.w, y: b.y + NODE_H / 2 };
      const k = LOOP_BEND;
      d = `M${start.x},${start.y} C${start.x + k},${start.y} ${end.x + k},${end.y} ${end.x},${end.y}`; arrow = arrowhead(end, -1, 0);
      mid = { x: Math.max(start.x, end.x) + 0.75 * k, y: (start.y + end.y) / 2 };
    } else {
      start = { x: a.x, y: a.y + NODE_H / 2 };
      end = { x: b.x, y: b.y + NODE_H / 2 };
      const k = LOOP_BEND;
      d = `M${start.x},${start.y} C${start.x - k},${start.y} ${end.x - k},${end.y} ${end.x},${end.y}`; arrow = arrowhead(end, 1, 0);
      mid = { x: Math.min(start.x, end.x) - 0.75 * k, y: (start.y + end.y) / 2 };
    }
    edges.push({ from: i, to: j, kind, d, start, end, arrow, mid });
  });
  return { width: base + widest + MARGIN + roomRight, height: bottom + MARGIN, frames, pos, framed, edges };
}
