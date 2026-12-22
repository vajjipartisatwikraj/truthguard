/**
 * A revision runs some steps again. The canvas shows each of them once; this groups the recorded steps by what they are
 * (the agent and the step) and keeps every round so the details bar can offer them.
 */
export interface RunNode { id: string; title: string; group?: string; steps: number[] }

export function collapseRounds(steps: { key: string; title: string }[], agentOf: (key: string, i: number) => string | undefined) {
  const nodes: RunNode[] = [];
  const byId = new Map<string, number>();
  const nodeOf: number[] = [];
  steps.forEach((st, i) => {
    const group = agentOf(st.key, i);
    const id = `${group ?? ''}:${st.key}`;
    let n = byId.get(id);
    if (n === undefined) {
      n = nodes.length;
      byId.set(id, n);
      nodes.push({ id, title: st.title.replace(/ \(round \d+\)$/, ''), group, steps: [] });
    }
    nodes[n].steps.push(i);
    nodeOf.push(n);
  });

  // an arrow for each way one node led to another, once
  const links: [number, number][] = [];
  const seen = new Set<string>();
  for (let i = 0; i + 1 < steps.length; i++) {
    const a = nodeOf[i], b = nodeOf[i + 1];
    const k = `${a}>${b}`;
    if (a !== b && !seen.has(k)) { seen.add(k); links.push([a, b]); }
  }
  return { nodes, links, nodeOf };
}
