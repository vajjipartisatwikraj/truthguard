import { layoutFlow, FRAME_GAP, FRAME_HEAD, NODE_H, GAP_Y, LOOP_ROOM } from './flowLayout';

describe('layoutFlow', () => {
  const plain = [{ key: 'a', items: [0, 1] }, { key: 'b', items: [2, 3] }, { key: 'c', items: [4] }];

  it('stacks the steps of an agent, and the agents, one below the other in one column', () => {
    const l = layoutFlow(5, plain, true);
    expect(l.pos[1].y - l.pos[0].y).toBe(NODE_H + GAP_Y);
    expect(new Set(l.pos.map((p) => p.x)).size).toBe(1);
    expect(l.frames[1].top - (l.frames[0].top + l.frames[0].h)).toBe(FRAME_GAP);
    expect(l.pos[2].y).toBe(l.frames[1].top + FRAME_HEAD);
  });

  it('joins agents with a straight arrow from one frame edge to the next', () => {
    const l = layoutFlow(5, plain, true);
    expect(l.edges.map((e) => e.kind)).toEqual(['down', 'down', 'down', 'down']);
    expect(l.edges[1].start.y).toBe(l.frames[0].top + l.frames[0].h);
    expect(l.edges[1].end.y).toBe(l.frames[1].top);
  });

  it('sends a revision back up the right side, and makes room for it', () => {
    // node 3 is the Critic sending the draft back to node 0
    const l = layoutFlow(4, [{ key: 'a', items: [0, 1] }, { key: 'b', items: [2, 3] }], true, [[0, 1], [1, 2], [2, 3], [3, 0]]);
    expect(l.edges.map((e) => e.kind)).toEqual(['down', 'down', 'down', 'loopBack']);
    expect(l.width).toBeGreaterThan(l.frames[0].left + l.frames[0].w + LOOP_ROOM);
  });

  it('draws an arrow into the middle of an agent down the left side', () => {
    const l = layoutFlow(4, [{ key: 'a', items: [0, 1] }, { key: 'b', items: [2, 3] }], true, [[0, 3]]);
    expect(l.edges.map((e) => e.kind)).toEqual(['loopAhead']);
    expect(l.frames[0].left).toBeGreaterThanOrEqual(LOOP_ROOM);
  });

  it('lays an agent marked as a row out left to right and wraps it after six steps', () => {
    const l = layoutFlow(9, [{ key: 'a', items: [0] }, { key: 'b', row: true, items: [1, 2, 3, 4, 5, 6, 7] }, { key: 'c', items: [8] }], true);
    expect(l.edges.map((e) => e.kind)).toEqual(['down', 'right', 'right', 'right', 'right', 'right', 'wrap', 'down']);
    expect(l.pos[2].y).toBe(l.pos[1].y);
    expect(l.pos[2].x).toBeGreaterThan(l.pos[1].x + l.pos[1].w);
    expect(l.pos[7].y).toBeGreaterThan(l.pos[6].y);
    expect(l.pos[7].x).toBe(l.pos[1].x);
    // the single-step agents are centred on the wide one
    const mid = (f: { left: number; w: number }) => f.left + f.w / 2;
    expect(mid(l.frames[0])).toBeCloseTo(mid(l.frames[1]));
  });

  it('puts every step in the column when there are no agents', () => {
    const l = layoutFlow(3, [0, 1, 2].map((i) => ({ key: String(i), items: [i] })), false);
    expect(l.edges.map((e) => e.kind)).toEqual(['down', 'down']);
    expect(l.pos[2].y).toBeGreaterThan(l.pos[1].y);
  });
});
