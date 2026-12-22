import { collapseRounds } from './collapseRounds';

const step = (key: string, title = key) => ({ key, title });

describe('collapseRounds', () => {
  // draft, check, the check sends it back (route), draft again, check again, decide, route
  const steps = [step('synthesize', 'Draft'), step('critic_judge', 'Judge'), step('route', 'Route'), step('synthesize', 'Draft (round 2)'), step('critic_judge', 'Judge (round 2)'), step('resolve', 'Decide'), step('route', 'Route')];
  const agentOf = (key: string, i: number) => (key === 'route' ? (i === 2 ? 'critic' : 'resolver') : key === 'synthesize' ? 'synthesizer' : key === 'resolve' ? 'resolver' : 'critic');

  it('shows a step that ran twice once, and keeps both rounds', () => {
    const { nodes, nodeOf } = collapseRounds(steps, agentOf);
    expect(nodes.map((n) => n.title)).toEqual(['Draft', 'Judge', 'Route', 'Decide', 'Route']);
    expect(nodes[0].steps).toEqual([0, 3]);
    expect(nodes[1].steps).toEqual([1, 4]);
    expect(nodeOf).toEqual([0, 1, 2, 0, 1, 3, 4]);
  });

  it('keeps the two Routes apart because they belong to different agents', () => {
    const { nodes } = collapseRounds(steps, agentOf);
    expect(nodes[2].group).toBe('critic');
    expect(nodes[4].group).toBe('resolver');
  });

  it('draws each arrow once, including the one that goes back', () => {
    const { links } = collapseRounds(steps, agentOf);
    expect(links).toEqual([[0, 1], [1, 2], [2, 0], [1, 3], [3, 4]]);
  });
});
