# Product
<!-- impeccable:product-schema 1 -->

Source: written from the user's build brief. The init interview was not run as separate rounds; the brief and the existing codebase answered it. Facts the user did not state are marked *(inferred)*.

## Platform
web

## Stack
React + Vite + TypeScript, no UI library (user decision: "built from scratch"). Backend: FastAPI (Python). Self-hosted font: Plus Jakarta Sans (user decision).

## What it is
TruthGuard answers policy questions from a library of versioned documents (policies, amendments, circulars, notices, FAQs). When documents disagree it decides which one applies, says why, and shows the evidence. When it cannot decide, it says so and escalates to a person.

## Users and jobs
- **End user** (employee or customer-facing staff) *(inferred)*: asks a policy question, needs the one value that applies today, the document behind it, and a clear signal when the answer is uncertain. Can escalate an answer to a person.
- **Knowledge admin**: keeps the document library and the trust rules correct. Uploads documents, works the review queue, decides escalations, changes the trust rules (authority order, tie-break policy, thresholds).
- **Auditor**: read-only. Reviews the conflict register and the evidence passports, verifies the hash chain, exports evidence.
- **Reviewer / demo viewer**: uses Dev Mode to watch how a question, an ingestion or an escalation moved through the pipeline step by step. Read-only.

## The mechanism people must understand
Retrieve every version of the matching rule, then decide by fixed rules: drop drafts and expired versions, follow explicit "replaces / amends / withdraws" links, then authority, then effective date. No language model decides the value. Each answer ends in one of five statuses: Consistent, Conflict resolved, Unresolved (escalated), Not covered, Needs clarification. Every answer carries an evidence passport, a hash-chained record that can be verified.

## Operating context
- Used at a desk, during working hours *(inferred)*; phone and tablet widths must work.
- Reference date for the demo corpus is 2025-06-30. The corpus is synthetic (420 documents, seeded conflicts) and must be labelled as such wherever numbers from it are shown.
- Sign-in is a demo choice of role, with no credentials, by the user's decision for this MVP. It must stay clearly marked as demo-only.

## Constraints
- All components built from scratch; one consistent set of reusable global components.
- Dev Mode is read-only, isolated from the product, and removable for production without touching other code.
- Responsive from phone to wide desktop; keyboard and screen-reader usable; reduced-motion respected.
- Status is never carried by colour alone.

## Voice
Plain, exact, short. States what happened and why, names the document and clause. No marketing language, no "AI assistant" persona, no exclamation marks.

## Anti-references
Generic "AI product" visuals: gradients, glow, glass, sparkle icons, gradient text, chat-bubble styling, icon tiles above headings, nested cards, vague marketing copy. Bootstrap/MUI-looking dashboards.

## Open decisions
- Production authentication (real identity provider, per-user accounts): out of scope for the MVP.
- Language model for phrasing answers: off by default (`USE_LLM=0`); answers use a fixed template.
