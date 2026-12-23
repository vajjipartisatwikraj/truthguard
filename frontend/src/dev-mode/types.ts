export type Kind = 'ask' | 'ingest' | 'delete' | 'escalation' | 'config';
export type StepStatus = 'ok' | 'warn' | 'fail' | 'skipped';
/** What does the work in a step: plain code, a language model call, a small local model, or a search index. */
export type WorkBy = 'code' | 'llm' | 'model' | 'search';

export interface Step {
  idx: number; key: string; title: string; status: StepStatus; duration_ms: number | null; detail: Record<string, any>; at: string;
}
export interface Run {
  id: string; kind: Kind; ref: string; title: string; status: 'ok' | 'warn' | 'fail'; summary: Record<string, any> | null;
  started_at: string; updated_at: string; step_count?: number; total_ms?: number; steps?: Step[];
}
export interface CatalogStep { key: string; title: string; where: string; does: string; agent?: string; by?: WorkBy }
/** A stage of a pipeline: the question it answers, what it is given and what it hands on. */
export interface CatalogAgent { key: string; title: string; icon: string; row?: boolean; asks?: string; takes?: string; gives?: string; note?: string }
export interface Pipeline { title: string; summary: string; steps: CatalogStep[]; agents?: CatalogAgent[] }
export interface Catalog {
  pipelines: Record<Kind, Pipeline>;
  components: { name: string; where: string; does: string }[];
  by?: Record<WorkBy, string>;
}
export interface GraphNode {
  id: string; doc_id: string | null; title: string; doc_type: string | null; effective_date: string | null; expiry_date: string | null;
  authority: number | null; status: string | null; version: string | null; degree: number; n_rules: number; rules: string[];
}
export interface GraphEdge {
  source: string; target: string; type: string; explicit: boolean; confidence: number | null; clauses: string | null; evidence: string | null;
  rules: { rule: string; values: Record<string, string> }[];
}
export interface Graph {
  nodes: GraphNode[]; edges: GraphEdge[];
  stats: { nodes: number; edges: number; linked_documents?: number; isolated_documents?: number; edge_types?: Record<string, number>; doc_types?: Record<string, number> };
}
export const KIND_LABEL: Record<Kind, string> = { ask: 'Question', ingest: 'Document', delete: 'Deletion', escalation: 'Escalation', config: 'Trust rules' };
export const KINDS: Kind[] = ['ask', 'ingest', 'delete', 'escalation', 'config'];
export const BY_LABEL: Record<WorkBy, string> = { code: 'Code', llm: 'Language model', model: 'Local model', search: 'Search index' };
