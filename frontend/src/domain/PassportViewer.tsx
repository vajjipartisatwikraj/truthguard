import { useState } from 'react';
import { Button, CodeBlock, KeyValue, Panel, Stack, StatusBadge, TabPanel, Table, Tabs, Badge, type Column } from '@/ui';
import { fmtDateTime, ruleLabel } from '@/lib/format';
import s from './PassportViewer.module.css';

type Tab = 'summary' | 'evidence' | 'raw';

interface Used { chunk_id: string; doc_id: string | null; doc_type: string | null; clause_no: string | null; value: string | null; effective_date: string | null; authority: number | null; why?: string }

/** A sealed record of one answer: what was asked, what the rules decided, and the hashes that chain it to the rest. */
export function PassportViewer({ passport: p }: { passport: Record<string, any> }) {
  const [tab, setTab] = useState<Tab>('summary');
  const r = p.resolution;
  const winners: Used[] = r.winners ?? [];
  const notUsed: Used[] = r.not_used ?? [];
  const cols: Column<Used & { applies: boolean }>[] = [
    { key: 'doc', header: 'Document', cell: (x) => <><strong>{x.doc_id ?? 'No id'}</strong><span className={s.sub}>{x.doc_type}{x.clause_no ? ` · clause ${x.clause_no}` : ''}</span></> },
    { key: 'val', header: 'Value', cell: (x) => x.value ?? '—' },
    { key: 'eff', header: 'Effective', cell: (x) => x.effective_date ?? 'unknown', hideBelow: 'sm' },
    { key: 'out', header: 'Outcome', cell: (x) => x.applies ? <Badge tone="ok" icon="check" size="sm">Applies</Badge> : <span><Badge size="sm">Not used</Badge><span className={s.sub}>{x.why}</span></span> },
  ];
  const rows = [...winners.map((w) => ({ ...w, applies: true })), ...notUsed.map((w) => ({ ...w, applies: false }))];
  const download = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(p, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url; a.download = `passport-${p.hash.slice(0, 10)}.json`; a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Panel
      title="Evidence passport"
      description="Each passport includes the hash of the one before it. Changing any record breaks the chain after it."
      actions={<Button size="sm" icon="download" onClick={download}>Download JSON</Button>}
    >
      <Stack gap={5}>
        <Tabs label="Passport sections" value={tab} onChange={setTab} tabs={[{ value: 'summary', label: 'Summary' }, { value: 'evidence', label: 'Evidence', count: rows.length }, { value: 'raw', label: 'Raw record' }]} />
        <TabPanel value="summary" active={tab}>
          <Stack gap={5}>
            <div className={s.top}>
              <StatusBadge status={r.status} />
              <strong className={s.value}>{r.final_value ?? 'No value'}</strong>
            </div>
            <KeyValue items={[
              { label: 'Question', value: p.question },
              { label: 'Answer', value: p.answer.text },
              { label: 'Decided by', value: ruleLabel(r.rule_applied) || '—' },
              { label: 'Reason', value: r.reason },
              { label: 'As-of date', value: p.as_of_date },
              { label: 'Region', value: p.region ?? 'not given' },
              { label: 'Policy', value: r.policy.replace('_', ' ') },
              { label: 'Trust rules', value: p.config.trust_config_version ? `version ${p.config.trust_config_version}` : 'not recorded' },
              { label: 'Answer written by', value: p.config.llm },
              { label: 'Logged', value: fmtDateTime(p.logged_at) },
            ]} />
            {r.steps.length ? (
              <div>
                <h3 className={s.h3}>Steps the Resolver took</h3>
                <ol className={s.steps}>{r.steps.map((t: string, i: number) => <li key={i}>{t}</li>)}</ol>
              </div>
            ) : null}
            {p.critic?.length ? (
              <div>
                <h3 className={s.h3}>Critic</h3>
                <ul className={s.steps}>{p.critic.map((c: any, i: number) => <li key={i}>Round {c.round}: {c.verdict.replace('_', ' ').toLowerCase()}{c.reason ? `. ${c.reason}` : ''}</li>)}</ul>
              </div>
            ) : null}
            <KeyValue items={[
              { label: 'This record', value: <code className={s.hash}>{p.hash}</code> },
              { label: 'Previous record', value: <code className={s.hash}>{p.prev_hash}</code> },
            ]} />
          </Stack>
        </TabPanel>
        <TabPanel value="evidence" active={tab}>
          <Table caption="Sources considered" columns={cols} rows={rows} rowKey={(x) => x.chunk_id} />
          <h3 className={s.h3 + ' ' + s.spaced}>Rules the retriever routed to</h3>
          <ul className={s.steps}>{(p.retrieval.routed_rules ?? []).map((x: any) => <li key={x.rule_key}><code>{x.rule_key}</code>{x.score != null ? ` · score ${Number(x.score).toFixed(2)}` : ''}</li>)}</ul>
        </TabPanel>
        <TabPanel value="raw" active={tab}><CodeBlock code={JSON.stringify(p, null, 2)} /></TabPanel>
      </Stack>
    </Panel>
  );
}
