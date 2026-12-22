import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api/client';
import { ErrorState, LoadingBlock, PageHeader, Panel, Stack, Tabs, type IconName } from '@/ui';
import { PipelineFlow } from './PipelineFlow';
import { KIND_LABEL, type Catalog, type Kind } from './types';
import s from './dev.module.css';

/** The four pipelines as designed, with what each step does and where the code lives. */
export function PipelinesPage() {
  const q = useQuery({ queryKey: ['dev-catalog'], queryFn: () => api.get<Catalog>('/api/dev/pipelines'), staleTime: Infinity });
  const [kind, setKind] = useState<Kind>('ask');
  const [sel, setSel] = useState<number | null>(null);
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data!.pipelines[kind];
  const step = sel != null ? p.steps[sel] : undefined;
  return (
    <>
      <PageHeader title="How it works" description="The pipelines behind every workflow. Select a step to see what it does and which function runs it." />
      <Stack gap={6}>
        <Tabs label="Pipeline" value={kind} onChange={(k) => { setKind(k); setSel(null); }} tabs={(Object.keys(KIND_LABEL) as Kind[]).map((k) => ({ value: k, label: q.data!.pipelines[k].title }))} />
        <Panel title={p.title} description={p.summary}>
          <Stack gap={5}>
            <PipelineFlow
              label={p.title} selected={sel} onSelect={setSel}
              groups={p.agents?.map((a) => ({ key: a.key, title: a.title, note: a.note, icon: a.icon as IconName, row: a.row }))}
              nodes={p.steps.map((x) => ({ key: x.key, title: x.title, state: 'idle' as const, group: x.agent }))}
              detail={step ? { title: step.title, onClose: () => setSel(null), body: <div className={s.stepInfo}><p>{step.does}</p><p className={s.compWhere}>{step.where}</p></div> } : null} />
            <p className={s.hint}>Select a node to see what it does and which function runs it.</p>
          </Stack>
        </Panel>
        <Panel title="Components" description="Each one is a package under truthguard/.">
          <div className={s.compGrid}>
            {q.data!.components.map((c) => <div key={c.name} className={s.comp}><p className={s.compName}>{c.name}</p><p>{c.does}</p><p className={s.compWhere}>{c.where}</p></div>)}
          </div>
        </Panel>
      </Stack>
    </>
  );
}
