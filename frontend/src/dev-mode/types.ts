export type Kind = 'ask' | 'ingest' | 'escalation' | 'config';
export type StepStatus = 'ok' | 'warn' | 'fail' | 'skipped';

export interface Step {
  idx: number; key: string; title: string; status: StepStatus; duration_ms: number | null; detail: Record<string, any>; at: string;
}
export interface Run {
  id: string; kind: Kind; ref: string; title: string; status: 'ok' | 'warn' | 'fail'; summary: Record<string, any> | null;
  started_at: string; updated_at: string; step_count?: number; total_ms?: number; steps?: Step[];
}
export interface CatalogStep { key: string; title: string; where: string; does: string; agent?: string }
export interface CatalogAgent { key: string; title: string; note: string; icon: string; row?: boolean }
export interface Catalog {
  pipelines: Record<Kind, { title: string; summary: string; steps: CatalogStep[]; agents?: CatalogAgent[] }>;
  components: { name: string; where: string; does: string }[];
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
export const KIND_LABEL: Record<Kind, string> = { ask: 'Question', ingest: 'Document', escalation: 'Escalation', config: 'Trust rules' };
