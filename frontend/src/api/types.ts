import type { AnswerStatus } from '@/ui';

export type Role = 'end_user' | 'admin' | 'auditor';

export interface PublicConfig { demo_auth: boolean; dev_mode: boolean; reference_date: string; roles: { role: Role; label: string }[] }
export interface Me { id: string; role: Role; name: string; label: string }

export interface Source {
  chunk_id: string; doc_uid: string; doc_id: string | null; title: string; doc_type: string | null; clause_no: string | null;
  text: string; value: string | null; authority: number | null; effective_date: string | null; expiry_date: string | null;
  doc_status: string | null; why: string; used: boolean; label: string | null; exception?: string | null;
}

export interface Escalation {
  id: string; question_id: string; source: 'auto' | 'user'; reason: string; state: 'open' | 'in_review' | 'resolved' | 'dismissed';
  assignee: string | null; resolution_value: string | null; resolution_note: string | null; created_by: string; created_at: string; updated_at: string;
  question_text?: string; answer_status?: AnswerStatus; answer_value?: string | null;
}

export interface NliRow { chunk_id: string; doc_id: string | null; doc_type: string | null; clause_no: string | null; authority: number | null; effective_date: string | null; text: string; via: string; entailment: number; contradiction: number; in_force: boolean; why: string; label: string | null }
export interface Claim {
  id: string; kind: 'fact' | 'ruling'; role?: string; text: string; cites: string[]; verdict: 'SUPPORTED' | 'UNSUPPORTED' | 'STALE' | 'CONTRADICTED';
  reasons: { code: string; message: string }[]; entailed_by: NliRow[]; contradicted_by: NliRow[]; in_force: boolean | null;
}
export interface Contradiction { a: { doc_id: string | null; clause_no: string | null; text: string }; b: { doc_id: string | null; clause_no: string | null; text: string }; contradiction: number; explained: boolean; how: string }

export interface Answer {
  id: string; text: string; asked?: string; region: string | null; as_of: string; status: AnswerStatus; final_value: string | null; answer: string;
  rule_applied: string; reason: string; resolution_steps: string[]; sources: Source[];
  clarification: { field: 'region' | 'subject' | 'facts'; options: string[]; topic?: string; attribute?: string; prompt?: string } | null;
  outcome?: 'verified' | 'unverified' | 'unavailable' | 'unchecked' | 'not_needed'; writer?: string; error?: string | null;
  claims?: Claim[]; rounds?: { round: number; route: string; issues: string[] }[]; contradictions?: Contradiction[];
  checks?: { nli_model: string; nli_pairs: number | null; critic_seconds: number | null };
  critic?: { verdict: string; action: string; reason: string; round: number }[];
  matched_rule?: string | null; relevance?: { ok: boolean; enabled: boolean; probability?: number; topic?: string; topic_cosine?: number } | null;
  passport_hash: string; trust_version: number; timings_ms: { retrieval: number; resolve: number; critic: number | null };
  asked_at: string; asked_by: string; escalation: Escalation | null;
}

export interface QuestionRow { id: string; text: string; status: AnswerStatus; final_value: string | null; created_at: string; user_id: string; passport_hash: string }
export interface Page<T> { total: number; items: T[] }

export interface DocRow {
  doc_uid: string; doc_id: string | null; title: string; doc_type: string | null; authority: number | null; status: string | null; version: string | null;
  effective_date: string | null; expiry_date: string | null; fmt: string; parse_method: string; n_pages: number; injection_flag: number; ingested_at: string;
}
export interface DocList extends Page<DocRow> { facets: { doc_type: Record<string, number>; status: Record<string, number> } }
export interface DocLink { type: string; explicit: number; confidence: number; clauses: string | null; uid: string; doc_id: string | null; title: string; doc_type: string | null }
export interface DocDetail extends Omit<DocRow, 'ingested_at'> {
  issue_date: string | null; filename: string; parse_conf: number; near_dup_of: string | null; ingested_at: string;
  clauses: { chunk_id: string; clause_no: string | null; section: string | null; page: number | null; text: string; rule_key: string | null; region: string | null; value_text: string | null; unit: string | null }[];
  links_out: DocLink[]; links_in: DocLink[]; review: { id: number; page: number | null; reason: string; detail: string }[];
}

export interface Job { id: string; filename: string; size: number; state: 'queued' | 'running' | 'done' | 'failed'; error: string | null; created_at: string; finished_at: string | null; result: Record<string, any> | null }
export interface ReviewItem { id: number; doc_uid: string | null; doc_id: string | null; title: string | null; page: number | null; reason: string; detail: string; ts: string; state: 'open' | 'reviewed'; note: string | null; acted_by: string | null }

export interface TrustConfig {
  policy: 'authority_gate' | 'date_first'; authority: Record<string, number>; link_types: string[];
  min_score: number | null; insufficient_threshold: number | null; critic_enabled: boolean; relevance_gate?: boolean; synthesizer?: 'gemma' | 'rules'; nli_threshold?: number; max_revisions?: number;
}
export interface TrustVersion { version: number; config: TrustConfig; note: string; created_by: string; created_at: string; audit_hash: string; changes?: string[]; unchanged?: boolean }

export interface RegisterRow { rule_key: string; topic: string; subject: string; region: string | null; n_docs: number; n_values: number; values: string[]; status: AnswerStatus; decided_by: string; final_value: string | null; reason: string }
export interface RegisterList extends Page<RegisterRow> { by_status: Record<string, number> }
export interface RuleVersion extends Omit<Source, 'used' | 'label'> { applies: boolean }
export interface RuleDetail { rule_key: string; topic: string; subject: string; region: string | null; as_of: string; status: AnswerStatus; final_value: string | null; rule_applied: string; reason: string; resolution_steps: string[]; versions: RuleVersion[] }

export interface PassportRow { hash: string; logged_at: string; question: string; status: AnswerStatus; final_value: string | null; rule_applied: string; trust_config_version: number | null; critic_verdicts: string[]; escalated: boolean }
export interface Chain { ok: boolean; entries: number; first_bad_line: number | null }

export interface Dashboard { role: Role; [k: string]: any }
