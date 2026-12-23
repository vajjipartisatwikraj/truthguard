import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { ErrorState, LinkButton, LoadingBlock, PageHeader, Panel, SegmentedControl, Stack, StatusBadge, Tabs, type IconName } from '@/ui';
import { PipelineFlow } from './PipelineFlow';
import { RunStory } from './RunStory';
import { StageGuide } from './StageGuide';
import { WorkTag } from './WorkTag';
import { KINDS, type Catalog, type Kind, type Run, type WorkBy } from './types';
import s from './dev.module.css';

/** The pipelines as designed: stage by stage, or as a diagram, with a real run followed from start to finish. */
export function PipelinesPage() {
  const q = useQuery({ queryKey: ['dev-catalog'], queryFn: () => api.get<Catalog>('/api/dev/pipelines'), staleTime: Infinity });
  const sample = useQuery({ queryKey: ['dev-sample'], queryFn: () => api.get<Run>('/api/dev/sample'), staleTime: Infinity });
  const [kind, setKind] = useState<Kind>('ask');
  const [view, setView] = useState<'stages' | 'diagram'>('stages');
  const [sel, setSel] = useState<number | null>(null);
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const catalog = q.data!;
  const kinds = KINDS.filter((k) => catalog.pipelines[k]);
  const p = catalog.pipelines[kind];
  const step = sel != null ? p.steps[sel] : undefined;
  const by = catalog.by ? (Object.entries(catalog.by) as [WorkBy, string][]) : [];
  return (
    <>
      <PageHeader
        title="How it works"
        description="What happens to a question or a document, stage by stage, and who does the work in each step."
        actions={<LinkButton to="/dev/sample" variant="primary" icon="play">Play a sample run</LinkButton>}
      />
      <Stack gap={6}>
        <Tabs label="Pipeline" value={kind} onChange={(k) => { setKind(k); setSel(null); }} tabs={kinds.map((k) => ({ value: k, label: catalog.pipelines[k].title }))} />
        <Panel
          title={p.title}
          description={p.summary}
          actions={<SegmentedControl label="View" value={view} onChange={(v) => { setView(v); setSel(null); }} options={[{ value: 'stages', label: 'Stages' }, { value: 'diagram', label: 'Diagram' }]} />}
        >
          <Stack gap={5}>
            {by.length ? (
              <dl className={s.legend} aria-label="Who does the work">
                {by.map(([k, v]) => <div key={k} className={s.legendRow}><dt><WorkTag by={k} /></dt><dd>{v}</dd></div>)}
              </dl>
            ) : null}
            {view === 'stages' ? <StageGuide pipeline={p} /> : (
              <>
                <PipelineFlow
                  label={p.title} selected={sel} onSelect={setSel}
                  groups={p.agents?.map((a) => ({ key: a.key, title: a.title, note: a.asks ?? a.note, icon: a.icon as IconName, row: a.row }))}
                  nodes={p.steps.map((x) => ({ key: x.key, title: x.title, state: 'idle' as const, group: x.agent }))}
                  detail={step ? {
                    title: step.title, onClose: () => setSel(null),
                    body: <div className={s.stepInfo}>{step.by ? <WorkTag by={step.by} /> : null}<p>{step.does}</p><p className={s.compWhere}>{step.where}</p></div>,
                  } : null} />
                <p className={s.hint}>Each frame is a stage and each box a step. Select a box to see what it does and which function runs it.</p>
              </>
            )}
          </Stack>
        </Panel>

        {kind === 'ask' && sample.data ? (
          <Panel
            title="Example: one question, start to finish"
            description="A real run, recorded once and shipped with Dev Mode. The writer gave the wrong reason for the winning source, so the Resolver sent the draft back once."
            actions={<LinkButton to="/dev/sample" icon="play">Replay it</LinkButton>}
          >
            <Stack gap={5}>
              <figure className={s.sampleQ}>
                <blockquote className={s.sampleText}>{sample.data.title}</blockquote>
                <figcaption className={s.sampleResult}>
                  {sample.data.summary?.status ? <StatusBadge status={sample.data.summary.status} size="sm" /> : null}
                  {sample.data.summary?.value ? <strong>{String(sample.data.summary.value)}</strong> : null}
                </figcaption>
              </figure>
              <RunStory steps={sample.data.steps ?? []} pipeline={catalog.pipelines.ask} label="The sample run, stage by stage" />
            </Stack>
          </Panel>
        ) : null}

        <Panel title="Components" description="Where each part lives in the code.">
          <dl className={s.compList}>
            {catalog.components.map((c) => (
              <div key={c.name} className={s.compRow}>
                <dt className={s.compName}>{c.name}</dt>
                <dd className={s.compDoes}>{c.does}<span className={s.compWhere}>{c.where}</span></dd>
              </div>
            ))}
          </dl>
        </Panel>
      </Stack>
    </>
  );
}
