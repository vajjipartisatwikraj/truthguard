Status: Built  
Last updated: 2026-12-06

# Domain components

Built from the global components; they know the shape of an answer.

## AnswerCard
The answer and everything needed to trust or challenge it, in one fixed order: status and as-of date, the question, the value (large) or the status meaning, the sentence, a clarification prompt when needed, why, the sources that apply, a comparison of all versions, how it was decided, the escalation, and a footer with the passport and trust-rules version. Same layout for all five statuses. The `[S1]` label markers in the template sentence are removed for display; the reason is not repeated when the sentence already contains it. Props: `answer`, `onClarify`, `onEscalate`, `showPassportLink`.

The clarification prompt has three forms. Region: one button per region. Staff group or product: a select and an Ask again button. Missing fact: the question the system needs answered (for example What is your hire date?), one single-line text field (up to 200 characters, a sentence is expected) and an Ask again button that stays disabled until something is typed. The sentence typed is added to the original question and the question is asked again. All three reuse the existing Select, TextField and Button components and the same row layout; no new tokens.

## SourceCitation
One clause: label, document id, type, clause number, title, quote, authority and effective date. Tinted fill, no border (it sits inside a panel).

## ConflictComparison
A table of every version of a rule: document, value, authority, effective date, outcome (Applies, or Not used with the reason). On phones the authority and date columns hide.

## EscalationCard
State badge, id, answer status, question, who raised it and why, who handles it, the decision. The admin queue passes an `actions` slot.

## PassportViewer
Tabs: Summary (question, answer, deciding rule, steps, hashes), Evidence (sources and routed rules), Raw record (JSON). Download as JSON. The hash and the previous hash are shown in full.

Code: `frontend/src/domain/`. Tests: `AnswerCard.test.tsx`.
