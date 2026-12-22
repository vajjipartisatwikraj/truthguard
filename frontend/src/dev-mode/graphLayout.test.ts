import { connectedGroups, layoutGraph } from './graphLayout';

const ids = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `n${i}` }));

describe('graph layout', () => {
  it('finds connected groups', () => {
    const g = connectedGroups(['a', 'b', 'c', 'd'], [{ source: 'a', target: 'b' }, { source: 'c', target: 'b' }]);
    expect(g.map((x) => x.length).sort()).toEqual([1, 3]);
  });

  it('places every node at a finite position, and the same graph gives the same picture', () => {
    const nodes = ids(12);
    const edges = [['n0', 'n1'], ['n1', 'n2'], ['n2', 'n3'], ['n4', 'n5'], ['n6', 'n7'], ['n7', 'n8'], ['n8', 'n6']].map(([source, target]) => ({ source, target }));
    const a = layoutGraph(nodes, edges, { showUnlinked: true });
    const b = layoutGraph(nodes, edges, { showUnlinked: true });
    expect(a.positions.size).toBe(12);
    for (const p of a.positions.values()) { expect(Number.isFinite(p.x)).toBe(true); expect(Number.isFinite(p.y)).toBe(true); }
    expect([...a.positions.entries()]).toEqual([...b.positions.entries()]);
  });

  it('keeps separate groups from overlapping', () => {
    const nodes = ids(9);
    const edges = [['n0', 'n1'], ['n1', 'n2'], ['n3', 'n4'], ['n4', 'n5'], ['n6', 'n7'], ['n7', 'n8']].map(([source, target]) => ({ source, target }));
    const { groups } = layoutGraph(nodes, edges, { width: 300 });
    for (let i = 0; i < groups.length; i++) for (let j = i + 1; j < groups.length; j++) {
      const a = groups[i], b = groups[j];
      const apart = a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y;
      expect(apart).toBe(true);
    }
  });

  it('omits unlinked documents unless asked', () => {
    const nodes = ids(5);
    const edges = [{ source: 'n0', target: 'n1' }];
    expect(layoutGraph(nodes, edges).positions.size).toBe(2);
    expect(layoutGraph(nodes, edges, { showUnlinked: true }).unlinked?.count).toBe(3);
  });
});
