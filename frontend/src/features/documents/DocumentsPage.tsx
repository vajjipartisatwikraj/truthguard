import { useDeferredValue, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { DocList, DocRow, Job } from '@/api/types';
import { useAuth } from '@/auth/AuthProvider';
import { Alert, Badge, Button, Dialog, EmptyState, ErrorState, FileDrop, LoadingBlock, PageHeader, Pagination, Panel, Select, Stack, Table, Tag, TextField, type Column } from '@/ui';
import { docType, fmtBytes, fmtDate } from '@/lib/format';
import c from '../common.module.css';

const LIMIT = 20;
const TYPES = ['DIRECTIVE', 'POLICY', 'AMENDMENT', 'CIRCULAR', 'NOTICE', 'FAQ'];

export function DocumentsPage() {
  const { me } = useAuth();
  const nav = useNavigate();
  const [text, setText] = useState('');
  const q = useDeferredValue(text);
  const [type, setType] = useState('');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  const [upload, setUpload] = useState(false);

  const list = useQuery({
    queryKey: ['documents', q, type, status, offset],
    queryFn: () => api.get<DocList>('/api/documents', { q, doc_type: type, status, limit: LIMIT, offset }),
    placeholderData: keepPreviousData,
  });

  const cols: Column<DocRow>[] = [
    { key: 'doc', header: 'Document', cell: (d) => <><strong>{d.doc_id ?? 'No id'}</strong><span className={c.sub}>{d.title}</span></> },
    { key: 'type', header: 'Type', cell: (d) => docType(d.doc_type), hideBelow: 'sm' },
    { key: 'auth', header: 'Authority', cell: (d) => d.authority ?? 'unknown', hideBelow: 'md' },
    { key: 'eff', header: 'Effective', cell: (d) => fmtDate(d.effective_date), hideBelow: 'sm' },
    { key: 'st', header: 'Status', cell: (d) => (
      <span>{d.status === 'DRAFT' ? <Badge tone="warn" size="sm">Draft</Badge> : <Badge tone="ok" size="sm">Approved</Badge>}{d.injection_flag ? <Tag tone="warn">Contains instructions aimed at an AI</Tag> : null}</span>) },
  ];

  return (
    <>
      <PageHeader
        title="Documents"
        description={list.data ? `${list.data.total} documents in the library.` : 'The documents answers are drawn from.'}
        actions={me?.role === 'admin' ? <Button variant="primary" icon="upload" onClick={() => setUpload(true)}>Add a document</Button> : undefined}
      />
      <Panel flush>
        <div className={c.toolbar}>
          <div className={c.grow}><TextField type="search" aria-label="Search documents" placeholder="Search by title or document id" value={text} onChange={(e) => { setText(e.target.value); setOffset(0); }} /></div>
          <div><Select aria-label="Document type" value={type} onChange={(e) => { setType(e.target.value); setOffset(0); }}>
            <option value="">All types</option>{TYPES.map((t) => <option key={t} value={t}>{docType(t)}{list.data?.facets.doc_type[t] ? ` (${list.data.facets.doc_type[t]})` : ''}</option>)}
          </Select></div>
          <div><Select aria-label="Approval status" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
            <option value="">Any status</option><option value="APPROVED">Approved</option><option value="DRAFT">Draft</option>
          </Select></div>
        </div>
        {list.isLoading ? <LoadingBlock /> : list.isError ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : (
          <>
            <Table caption="Documents" columns={cols} rows={list.data!.items} rowKey={(d) => d.doc_uid} onRowClick={(d) => nav(`/documents/${d.doc_uid}`)}
              empty={<EmptyState icon="files" title="No documents match">Try a different search or clear the filters.</EmptyState>} />
            <Pagination total={list.data!.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Panel>
      <UploadDialog open={upload} onClose={() => setUpload(false)} />
    </>
  );
}

function UploadDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [jobId, setJobId] = useState<string | null>(null);
  const start = useMutation({ mutationFn: (f: File) => api.upload<Job>('/api/documents/upload', f), onSuccess: (j) => setJobId(j.id) });
  const job = useQuery({
    queryKey: ['job', jobId], enabled: !!jobId,
    queryFn: async () => {
      const j = await api.get<Job>(`/api/documents/jobs/${jobId}`);
      if (j.state === 'done' || j.state === 'failed') { qc.invalidateQueries({ queryKey: ['documents'] }); qc.invalidateQueries({ queryKey: ['dashboard'] }); }
      return j;
    },
    refetchInterval: (query) => (query.state.data && ['done', 'failed'].includes(query.state.data.state) ? false : 1500),
  });
  const close = () => { setJobId(null); start.reset(); onClose(); };
  const j = job.data;
  const finished = j && ['done', 'failed'].includes(j.state);

  return (
    <Dialog open={open} onClose={close} title="Add a document" footer={<Button variant={finished ? 'primary' : 'ghost'} onClick={close}>{finished ? 'Done' : 'Close'}</Button>}>
      <Stack gap={4}>
        {!jobId ? (
          <>
            <p>The file is read (scanned pages go through OCR), split into clauses, linked to other documents and added to the search index. Answers are paused while this happens.</p>
            <FileDrop accept={['.pdf', '.docx', '.txt']} maxMb={25} busy={start.isPending} onFile={(f) => start.mutate(f)} error={start.isError ? start.error.message : null} />
          </>
        ) : (
          <div className={c.stackGap} aria-live="polite">
            <p><strong>{j?.filename ?? 'Uploading'}</strong>{j ? <span className={c.muted}> · {fmtBytes(j.size)}</span> : null}</p>
            {!j || j.state === 'queued' || j.state === 'running' ? <LoadingBlock label={j?.state === 'running' ? 'Reading and indexing the document' : 'Waiting for the engine'} /> : null}
            {j?.state === 'failed' ? <Alert tone="danger" title="The document could not be added">{j.error}</Alert> : null}
            {j?.state === 'done' && j.result ? (
              j.result.ingested ? (
                <Alert tone="ok" title="Document added" action={j.result.doc_uid ? <Link to={`/documents/${j.result.doc_uid}`} onClick={close}>Open</Link> : undefined}>
                  {j.result.chunks} clauses and paragraphs are now searchable. {Object.values(j.result.review_queue ?? {}).length ? 'Some items were put in the review queue.' : ''}
                </Alert>
              ) : (
                <Alert tone="warn" title={j.result.duplicate ? 'This document is already in the library' : 'Nothing new was added'}>
                  {j.result.duplicate ? 'An identical file was ingested before.' : j.result.near_duplicate ? 'Another file with the same content exists.' : 'No readable content was found.'}
                </Alert>
              )
            ) : null}
          </div>
        )}
      </Stack>
    </Dialog>
  );
}
