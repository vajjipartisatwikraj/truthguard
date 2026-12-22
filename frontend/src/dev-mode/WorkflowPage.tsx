import { useEffect, useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { Badge, Button, ErrorState, KeyValue, LinkButton, LoadingBlock, PageHeader, Panel, SegmentedControl, Stack, type IconName } from '@/ui';
import { fmtDateTime, fmtMs } from '@/lib/format';
import { PipelineFlow, type FlowNode } from './PipelineFlow';
import { useReplay } from './useReplay';
import { useFullscreen } from './useFullscreen';
import { collapseRounds } from './collapseRounds';
import { StepDetail } from './StepDetail';
import { KIND_LABEL, type Catalog, type Run } from './types';
import s from './dev.module.css';

export function WorkflowPage() {
  const { id } = useParams();
  const run = useQuery({ queryKey: ['dev-run', id], queryFn: () => api.get<Run>(`/api/dev/workflows/${id}`) });
  const catalog = useQuery({ queryKey: ['dev-catalog'], queryFn: () => api.get<Catalog>('/api/dev/pipelines'), staleTime: Infinity });
  if (run.isLoading) return <LoadingBlock />;
  if (run.isError) return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  return <Replay key={run.data!.id} run={run.data!} catalog={catalog.data} />;
}

function Replay({ run, catalog }: { run: Run; catalog?: Catalog }) {
  const steps = useMemo(() => run.steps ?? [], [run.steps]);
  const [speed, setSpeed] = useState('1');
  /** The node the reader opened and which of its rounds they are reading. */
  const [picked, setPicked] = useState<{ node: number; round: number } | null>(null);
  const fs = useFullscreen<HTMLDivElement>();
  const r = useReplay(useMemo(() => steps.map((x) => x.duration_ms), [steps]), Number(speed));
  const info = (key: string) => catalog?.pipelines[run.kind]?.steps.find((x) => x.key === key);

  // play once when the page opens
  const { play } = r;
  useEffect(() => {
    const t = window.setTimeout(play, 350);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const pipeline = catalog?.pipelines[run.kind];
  const groups = pipeline?.agents?.map((a) => ({ key: a.key, title: a.title, note: a.note, icon: a.icon as IconName, row: a.row }));
  /** The agent a step belongs to. A Route right after a Critic step is the Critic sending the draft back; any other Route is the Resolver's check. */
  const agentOf = (key: string, i: number) => {
    if (key === 'route' && steps[i - 1]?.key.startsWith('critic_')) return 'critic';
    if (key === 'retrieve') return 'retriever';          // runs recorded before the Retriever was split into steps
    return pipeline?.steps.find((x) => x.key === key)?.agent;
  };

  // a step that ran again (a revision) is one node with several rounds
  const { nodes: runNodes, links, nodeOf } = useMemo(() => collapseRounds(steps, agentOf), [steps, pipeline]);   // eslint-disable-line react-hooks/exhaustive-deps
  const reached = (i: number) => i < r.index || (i === r.index && r.phase === 'settled');
  const nodes: FlowNode[] = runNodes.map((n) => {
    const settled = n.steps.filter(reached);
    const running = n.steps.includes(r.index) && !reached(r.index);
    const last = settled.length ? steps[settled[settled.length - 1]] : null;
    return { key: n.id, title: n.title, group: n.group, ms: last?.duration_ms, rounds: settled.length + (running ? 1 : 0), state: running ? 'running' : last ? last.status : 'pending' };
  });
  const shownStep = picked ? runNodes[picked.node].steps[picked.round] : r.index >= 0 ? r.index : null;
  const shown = shownStep != null ? nodeOf[shownStep] : null;
  const done = r.index >= steps.length - 1 && r.phase === 'settled';

  return (
    <>
      <PageHeader
        title={run.title}
        description={`${KIND_LABEL[run.kind]} workflow · ${fmtDateTime(run.started_at)}`}
        actions={<LinkButton to="/dev" variant="ghost" icon="chevron-left">All workflows</LinkButton>}
      />
      <Stack gap={6}>
        <Panel
          title="Pipeline"
          description={catalog?.pipelines[run.kind]?.summary}
          actions={<Badge tone={run.status === 'ok' ? 'ok' : run.status === 'warn' ? 'warn' : 'danger'} size="sm">{run.status === 'ok' ? 'Completed' : run.status === 'warn' ? 'Needs attention' : 'Failed'}</Badge>}
        >
          <div ref={fs.ref} className={s.fsFrame}>
            <div className={s.controls} role="group" aria-label="Replay controls">
              {r.playing
                ? <Button size="sm" icon="pause" onClick={r.pause}>Pause</Button>
                : <Button size="sm" variant="primary" icon={done ? 'repeat' : 'play'} onClick={() => { setPicked(null); r.play(); }}>{done ? 'Replay' : r.index < 0 ? 'Play' : 'Continue'}</Button>}
              <Button size="sm" icon="step-forward" disabled={done} onClick={() => { setPicked(null); r.stepForward(); }}>Next step</Button>
              <Button size="sm" variant="ghost" icon="rewind" onClick={() => { setPicked(null); r.restart(); }}>Restart</Button>
              <Button size="sm" variant="ghost" disabled={done} onClick={() => { setPicked(null); r.finish(); }}>Skip to end</Button>
              <span className={s.grow} />
              {fs.supported ? <Button size="sm" icon={fs.active ? 'x' : 'expand'} onClick={fs.toggle} aria-pressed={fs.active}>{fs.active ? 'Exit full screen' : 'Full screen'}</Button> : null}
              <SegmentedControl label="Speed" value={speed} onChange={setSpeed} options={[{ value: '0.5', label: '0.5×' }, { value: '1', label: '1×' }, { value: '2', label: '2×' }]} />
            </div>
            <PipelineFlow label={`${KIND_LABEL[run.kind]} pipeline`} nodes={nodes} links={links} groups={groups} fill={fs.active} selected={shown}
              onSelect={(n) => {
                const mine = runNodes[n].steps;
                const upto = Math.max(r.index, mine[0]);
                r.jump(upto);
                setPicked({ node: n, round: Math.max(0, mine.filter((i) => i <= upto).length - 1) });
              }}
              detail={picked ? (() => {
                const n = runNodes[picked.node];
                const st = steps[n.steps[picked.round]];
                return {
                  title: `Step ${picked.node + 1} of ${runNodes.length}`,
                  onClose: () => setPicked(null),
                  body: (
                    <div className={s.rounds}>
                      {n.steps.length > 1 ? (
                        <SegmentedControl label="Round" value={String(picked.round)}
                          onChange={(v) => { const k = Number(v); r.jump(Math.max(r.index, n.steps[k])); setPicked({ node: picked.node, round: k }); }}
                          options={n.steps.map((_, k) => ({ value: String(k), label: `Round ${k + 1}` }))} />
                      ) : null}
                      <StepDetail step={st} info={info(st.key)} />
                    </div>
                  ),
                };
              })() : null} />
            <p className={s.hint}>Select a node to read what that step did.</p>
          </div>
        </Panel>

        <Panel title="Run summary">
          <KeyValue columns={2} items={[
            { label: 'Reference', value: <code>{run.ref}</code> },
            { label: 'Steps', value: String(steps.length) },
            { label: 'Total time', value: fmtMs(steps.reduce((a, x) => a + (x.duration_ms ?? 0), 0)) || '—' },
            { label: 'Last update', value: fmtDateTime(run.updated_at) },
            ...Object.entries(run.summary ?? {}).map(([k, v]) => ({ label: k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()), value: String(v) })),
          ]} />
        </Panel>
      </Stack>
    </>
  );
}
