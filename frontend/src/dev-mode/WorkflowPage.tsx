import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { Badge, Button, ErrorState, KeyValue, LinkButton, LoadingBlock, PageHeader, Panel, SegmentedControl, Stack, StatusBadge, type IconName } from '@/ui';
import { fmtDateTime, fmtMs } from '@/lib/format';
import { PipelineFlow, type FlowNode } from './PipelineFlow';
import { RunStory } from './RunStory';
import { useReplay } from './useReplay';
import { useFullscreen } from './useFullscreen';
import { collapseRounds } from './collapseRounds';
import { StepDetail } from './StepDetail';
import { partOf, plainTitle, stageOf } from './story';
import { KIND_LABEL, type Catalog, type Run } from './types';
import s from './dev.module.css';

const useCatalog = () => useQuery({ queryKey: ['dev-catalog'], queryFn: () => api.get<Catalog>('/api/dev/pipelines'), staleTime: Infinity });

export function WorkflowPage() {
  const { id } = useParams();
  const run = useQuery({ queryKey: ['dev-run', id], queryFn: () => api.get<Run>(`/api/dev/workflows/${id}`) });
  const catalog = useCatalog();
  if (run.isLoading) return <LoadingBlock />;
  if (run.isError) return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  return <Replay key={run.data!.id} run={run.data!} catalog={catalog.data} />;
}

/** The run shipped with Dev Mode: a real question, recorded once, so the replay can be learned on an empty install. */
export function SampleWorkflowPage() {
  const run = useQuery({ queryKey: ['dev-sample'], queryFn: () => api.get<Run>('/api/dev/sample'), staleTime: Infinity });
  const catalog = useCatalog();
  if (run.isLoading) return <LoadingBlock />;
  if (run.isError) return <ErrorState error={run.error} onRetry={() => run.refetch()} />;
  return (
    <Replay run={run.data!} catalog={catalog.data} back={{ to: '/dev/pipelines', label: 'How it works' }}
      subtitle="Sample run, recorded from a real question"
      intro={<p className={s.intro}>The person asks whether they may fly Business Class. Two documents disagree: the 2025 handbook allows it on flights over 6 hours,
        a 2026 directive makes Economy mandatory under 10 hours. Watch the writer give the wrong reason for the winner, the Resolver send the draft back, and the rewrite pass.</p>} />
  );
}

function Replay({ run, catalog, back = { to: '/dev', label: 'All workflows' }, subtitle, intro }: {
  run: Run; catalog?: Catalog; back?: { to: string; label: string }; subtitle?: string; intro?: ReactNode;
}) {
  const steps = useMemo(() => run.steps ?? [], [run.steps]);
  const pipeline = catalog?.pipelines[run.kind];
  const [view, setView] = useState<'story' | 'diagram'>('story');
  const [speed, setSpeed] = useState('1');
  /** The node the reader opened in the diagram and which of its rounds they are reading. */
  const [picked, setPicked] = useState<{ node: number; round: number } | null>(null);
  const fs = useFullscreen<HTMLDivElement>();
  const r = useReplay(useMemo(() => steps.map((x) => x.duration_ms), [steps]), Number(speed));
  const info = (key: string) => pipeline?.steps.find((x) => x.key === key);
  // play once when the page opens
  const { play } = r;
  useEffect(() => {
    const t = window.setTimeout(play, 350);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const reached = (i: number) => i < r.index || (i === r.index && r.phase === 'settled');
  const done = r.index >= steps.length - 1 && r.phase === 'settled';
  const parts = Math.max(1, ...steps.map(partOf));
  const rewrites = Math.max(0, steps.filter((x) => x.key === 'synthesize' && !x.detail?.skipped).length - parts);
  const total = steps.reduce((a, x) => a + (x.duration_ms ?? 0), 0);
  const answer = run.summary?.status as string | undefined;

  // ---- the diagram: a step that ran again (a rewrite, or the next part) is one node with several rounds
  const groups = pipeline?.agents?.map((a) => ({ key: a.key, title: a.title, note: a.asks ?? a.note, icon: a.icon as IconName, row: a.row }));
  const { nodes: runNodes, links, nodeOf } = useMemo(() => collapseRounds(steps, (_k, i) => stageOf(steps[i], pipeline)), [steps, pipeline]);
  const linkLabels = useMemo(() => links.map(([a, b]) => {
    for (let i = 0; i + 1 < steps.length; i++) if (nodeOf[i] === a && nodeOf[i + 1] === b) return partOf(steps[i + 1]) !== partOf(steps[i]) ? 'next part' : undefined;
    return undefined;
  }), [links, nodeOf, steps]);
  const nodes: FlowNode[] = runNodes.map((n) => {
    const settled = n.steps.filter(reached);
    const running = n.steps.includes(r.index) && !reached(r.index);
    const last = settled.length ? steps[settled[settled.length - 1]] : null;
    return { key: n.id, title: plainTitle(n), group: n.group, ms: last?.duration_ms, rounds: settled.length + (running ? 1 : 0), state: running ? 'running' : last ? last.status : 'pending' };
  });
  const shownStep = picked ? runNodes[picked.node].steps[picked.round] : r.index >= 0 ? r.index : null;
  const shown = shownStep != null ? nodeOf[shownStep] : null;
  const roundLabel = (i: number) => {
    const st = steps[i];
    const k = /\(round (\d+)\)$/.exec(st.title)?.[1] ?? '1';
    return parts > 1 ? `Part ${partOf(st)}${k !== '1' ? `, round ${k}` : ''}` : `Round ${k}`;
  };
  const clearPick = () => setPicked(null);

  return (
    <>
      <PageHeader
        title={run.title}
        description={subtitle ?? `${KIND_LABEL[run.kind]} workflow · ${fmtDateTime(run.started_at)}`}
        actions={<LinkButton to={back.to} variant="ghost" icon="chevron-left">{back.label}</LinkButton>}
      />
      <Stack gap={6}>
        {intro}
        <div className={s.result} aria-label="Result" role="group">
          {answer ? <StatusBadge status={answer} /> : <Badge tone={run.status === 'ok' ? 'ok' : run.status === 'warn' ? 'warn' : 'danger'}>{run.status === 'ok' ? 'Completed' : run.status === 'warn' ? 'Needs attention' : 'Failed'}</Badge>}
          {run.summary?.value ? <strong className={s.resultValue}>{String(run.summary.value)}</strong> : null}
          <span className={s.resultMeta}>
            {[`${steps.length} steps`, fmtMs(total), parts > 1 ? `${parts} parts` : '', rewrites ? `${rewrites} ${rewrites === 1 ? 'rewrite' : 'rewrites'}` : ''].filter(Boolean).join(' · ')}
          </span>
        </div>
        <Panel
          title="How it ran"
          description={pipeline?.summary}
          actions={<SegmentedControl label="View" value={view} onChange={(v) => { setView(v); clearPick(); }} options={[{ value: 'story', label: 'Story' }, { value: 'diagram', label: 'Diagram' }]} />}
        >
          <div ref={fs.ref} className={s.fsFrame}>
            <div className={s.controls} role="group" aria-label="Replay controls">
              {r.playing
                ? <Button size="sm" icon="pause" onClick={r.pause}>Pause</Button>
                : <Button size="sm" variant="primary" icon={done ? 'repeat' : 'play'} onClick={() => { clearPick(); r.play(); }}>{done ? 'Replay' : r.index < 0 ? 'Play' : 'Continue'}</Button>}
              <Button size="sm" icon="step-forward" disabled={done} onClick={() => { clearPick(); r.stepForward(); }}>Next step</Button>
              <Button size="sm" variant="ghost" icon="rewind" onClick={() => { clearPick(); r.restart(); }}>Restart</Button>
              <Button size="sm" variant="ghost" disabled={done} onClick={() => { clearPick(); r.finish(); }}>Show all</Button>
              <span className={s.grow} />
              {view === 'diagram' && fs.supported ? <Button size="sm" icon={fs.active ? 'x' : 'expand'} onClick={fs.toggle} aria-pressed={fs.active}>{fs.active ? 'Exit full screen' : 'Full screen'}</Button> : null}
              <SegmentedControl label="Speed" value={speed} onChange={setSpeed} options={[{ value: '0.5', label: '0.5×' }, { value: '1', label: '1×' }, { value: '2', label: '2×' }]} />
            </div>
            {view === 'story' ? (
              <RunStory steps={steps} pipeline={pipeline} reached={reached} running={r.phase === 'running' ? r.index : -1} follow={r.playing} />
            ) : (
              <PipelineFlow label={`${KIND_LABEL[run.kind]} pipeline`} nodes={nodes} links={links} linkLabels={linkLabels} groups={groups} fill={fs.active} selected={shown}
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
                    onClose: clearPick,
                    body: (
                      <div className={s.rounds}>
                        {n.steps.length > 1 ? (
                          <SegmentedControl label="Round" value={String(picked.round)}
                            onChange={(v) => { const k = Number(v); r.jump(Math.max(r.index, n.steps[k])); setPicked({ node: picked.node, round: k }); }}
                            options={n.steps.map((i, k) => ({ value: String(k), label: roundLabel(i) }))} />
                        ) : null}
                        <StepDetail step={st} info={info(st.key)} />
                      </div>
                    ),
                  };
                })() : null} />
            )}
            <p className={s.hint}>
              {view === 'story'
                ? 'Each entry is one stage, in the order the run went. Open “How it did it” to see the steps and everything recorded about them.'
                : 'Each frame is a stage and each box a step. Select a box to read what that step did.'}
            </p>
          </div>
        </Panel>
        <Panel title="Run details">
          <KeyValue columns={2} items={[
            { label: 'Reference', value: <code>{run.ref}</code> },
            { label: 'Steps', value: String(steps.length) },
            { label: 'Total time', value: fmtMs(total) || '—' },
            { label: 'Last update', value: fmtDateTime(run.updated_at) },
            ...Object.entries(run.summary ?? {}).map(([k, v]) => ({ label: k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()), value: String(v) })),
          ]} />
        </Panel>
      </Stack>
    </>
  );
}
