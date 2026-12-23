import { buildVisits, goesBack, partOf, plainTitle, stageOf, stepSummary, visitStatus, visitSummary } from './story';
import type { Pipeline, Step } from './types';

const pipeline: Pipeline = {
  title: 'Answering a question', summary: '',
  agents: [
    { key: 'analyzer', title: 'Read the question', icon: 'help' },
    { key: 'retriever', title: 'Find the rule', icon: 'search' },
    { key: 'synthesizer', title: 'Write a draft', icon: 'edit' },
    { key: 'critic', title: 'Check the draft', icon: 'shield' },
    { key: 'resolver', title: 'Decide', icon: 'scale' },
    { key: 'output', title: 'Deliver', icon: 'fingerprint' },
  ],
  steps: [
    { key: 'analyze', agent: 'analyzer', title: '', where: '', does: '' },
    { key: 'relevance', agent: 'retriever', title: '', where: '', does: '' },
    { key: 'synthesize', agent: 'synthesizer', title: '', where: '', does: '' },
    { key: 'critic_judge', agent: 'critic', title: '', where: '', does: '' },
    { key: 'resolve', agent: 'resolver', title: '', where: '', does: '' },
    { key: 'route', agent: 'resolver', title: '', where: '', does: '' },
    { key: 'finalize', agent: 'output', title: '', where: '', does: '' },
  ],
};
let n = 0;
const step = (key: string, title: string, detail: Record<string, any> = {}, status: Step['status'] = 'ok'): Step =>
  ({ idx: n++, key, title, status, duration_ms: 1, detail, at: '' });

// the Resolver overrules the draft once, then the rewrite passes
const run: Step[] = [
  step('analyze', 'Analyze the question', { search_text: 'Can I fly business?', facts: [{ name: 'trip_duration', value: '7-hour' }], as_of: '2026-12-29' }),
  step('relevance', 'Relevance check', { happened: 'Topic match 94%.' }),
  step('synthesize', 'Synthesize the draft', { writer: 'Gemini (flash)', claims: [{}, {}, {}], written_with: 'the passages only' }),
  step('critic_judge', 'Judge', { route: 'pass', verdicts: { SUPPORTED: 3 }, goes_to: 'Resolver' }),
  step('resolve', 'Resolver: apply the trust rules', { status: 'CONFLICT_RESOLVED', final_value: 'Economy Class', reason: 'Higher authority wins.' }),
  step('route', 'Route', { route: 'revise', goes_to: 'Synthesizer', issues: ['C3: wrong reason'], note: 'compared with the decision' }, 'warn'),
  step('synthesize', 'Synthesize the draft (round 2)', { writer: 'Gemini (flash)', claims: [{}, {}, {}], fixing: ['C3: wrong reason'] }),
  step('critic_judge', 'Judge (round 2)', { route: 'pass', verdicts: { SUPPORTED: 3 } }),
  step('route', 'Route (round 2)', { route: 'pass', goes_to: 'Finalize', note: 'compared with the decision' }),
  step('finalize', 'Finalize: cite and set the status', { status: 'CONFLICT_RESOLVED', cited: 2 }),
];

describe('run story', () => {
  it('tells the run as visits to stages, in the order they happened', () => {
    const v = buildVisits(run, pipeline);
    expect(v.map((x) => `${x.title}#${x.round}`)).toEqual([
      'Read the question#1', 'Find the rule#1', 'Write a draft#1', 'Check the draft#1', 'Decide#1',
      'Write a draft#2', 'Check the draft#2', 'Decide#2', 'Deliver#1',
    ]);
    expect(v[4].steps).toEqual([4, 5]);
    expect(v[2].number).toBe(3);
  });

  it('gives a Route to the Critic or the Resolver by what it compared', () => {
    expect(stageOf(run[5], pipeline)).toBe('resolver');
    expect(stageOf(step('route', 'Route', { route: 'revise', issues: ['x'] }), pipeline)).toBe('critic');
  });

  it('marks the loop back to the writer', () => {
    const v = buildVisits(run, pipeline);
    expect(goesBack(v[4], v[5])).toBe(true);
    expect(goesBack(v[3], v[4])).toBe(false);
  });

  it('says what a stage came to in plain words', () => {
    const v = buildVisits(run, pipeline);
    expect(visitSummary(v[0], run)[1]).toBe('About the person: trip duration 7-hour.');
    expect(visitSummary(v[4], run)).toEqual(['Conflict resolved: Economy Class. Higher authority wins.', 'Sent back to the writer: C3: wrong reason']);
    expect(visitStatus(v[4].steps.map((i) => run[i]))).toBe('warn');
    expect(stepSummary(run[6])).toBe('Gemini rewrote the draft (3 claims), fixing: C3: wrong reason');
  });

  it('keeps the parts of a question apart', () => {
    const parts = [step('analyze', 'Part 1: Analyze the question'), step('finalize', 'Part 1: Finalize'), step('analyze', 'Part 2: Analyze the question (round 2)')];
    expect(parts.map(partOf)).toEqual([1, 1, 2]);
    expect(plainTitle(parts[2])).toBe('Analyze the question');
    const v = buildVisits(parts, pipeline);
    expect(v.map((x) => [x.part, x.round])).toEqual([[1, 1], [1, 1], [2, 1]]);
    expect(goesBack(v[1], v[2])).toBe(false);
  });

  it('makes every step its own entry in a pipeline without stages', () => {
    const flat: Pipeline = { title: '', summary: '', steps: [{ key: 'request', title: '', where: '', does: '' }, { key: 'reload', title: '', where: '', does: '' }] };
    const v = buildVisits([step('request', 'Delete requested', { document: 'HR-1', by: 'Ada' }), step('reload', 'Reload')], flat);
    expect(v.map((x) => [x.title, x.number])).toEqual([['Delete requested', 1], ['Reload', 2]]);
    expect(visitSummary(v[0], [step('request', 'x', { document: 'HR-1', by: 'Ada' })])).toEqual(['HR-1 deleted by Ada.']);
  });
});
