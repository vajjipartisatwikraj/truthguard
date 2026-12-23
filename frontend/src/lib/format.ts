const date = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
const dateTime = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

export function fmtDate(iso?: string | null): string {
  if (!iso) return 'unknown';
  const d = new Date(iso.length === 10 ? iso + 'T00:00:00' : iso);
  return Number.isNaN(d.getTime()) ? iso : date.format(d);
}

export function fmtDateTime(iso?: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : dateTime.format(d);
}

export const shortHash = (h?: string | null, n = 10) => (h ? h.slice(0, n) : '');

export const fmtMs = (ms?: number | null) => (ms == null ? '' : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`);

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

const DOC_TYPE: Record<string, string> = { DIRECTIVE: 'Directive', POLICY: 'Policy', AMENDMENT: 'Amendment', CIRCULAR: 'Circular', NOTICE: 'Notice', FAQ: 'FAQ' };
export const docType = (t?: string | null) => (t ? DOC_TYPE[t] ?? t : 'Document');

export const RULE_LABEL: Record<string, string> = {
  no_conflict: 'No conflict', explicit_supersession: 'Explicit replace or amend link', authority_gate: 'Higher authority wins',
  effective_date: 'Latest effective date', not_in_force: 'Only version in force', withdrawal: 'Withdrawn', supersession_loop: 'Replacement loop',
  unknown_date: 'Unknown date', not_relevant: 'Closest rule is about something else', unsupported_question: 'Question type not supported', subject_missing: 'Staff group or product missing', nli_contradiction: 'Sources contradict each other', unverified: 'Could not be verified', tie: 'Same authority and date', scope: 'Region does not match', scope_missing: 'Region missing', not_covered: 'No matching rule',
};
export const ruleLabel = (r?: string | null) => (r ? RULE_LABEL[r] ?? r.replace(/_/g, ' ') : '');

export const ruleName = (topic: string, subject: string, region?: string | null) => `${cap(topic)}: ${subject}${region ? ` (${region})` : ''}`;
function cap(s: string) { return s ? s[0].toUpperCase() + s.slice(1) : s; }
