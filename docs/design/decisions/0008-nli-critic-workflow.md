# 0008: The workflow follows the two architecture diagrams, with an NLI Critic

Status: Accepted  
Date: 2026-12-07  
Decided by: Project owner (architecture); implementation notes by the design agent

## Context
The first Critic compared extracted values and had no NLI, although detecting contradiction and entailment between passages is the central objective of the project. The answer was a fixed sentence, so there were no claims for a Critic to attack.

## Decision
`answering/workflow.py` runs: **Analyze, Retrieve, Synthesize, Critic, Resolver, Finalize, Passport**, with the loop "revise" (Critic back to Synthesize). This follows the agent-loop diagram (Retriever, Synthesizer, Critic, Resolver). An earlier version of this record, and the first build, ran the Resolver before the Synthesizer; that order was replaced on 2026-12-07.
- The Synthesizer drafts from the passages **before any trust rule has decided**. The rule-based drafter proposes with a naive guess (latest date wins among sources that are not out of date); Gemma proposes from the passages and the staleness facts.
- The Critic establishes facts (entailed, contradicting, out of date, exception group named) and passes them to the Resolver.
- The Resolver applies the trust rules to those findings and decides alone. If the draft's ruling differs from the decision (`check_rulings`), the draft goes back to the Synthesizer together with the decision, up to the revision limit.
- **Analyze** (`answering/analyze.py`): as-of date, region, what is being asked. A question for a list, a person, a reason or a procedure is turned away with the reason. After retrieval, a question that names no staff group or product asks which.
- **Synthesize**: a draft = answer paragraph + claims (one fact each, with citations, plus rulings about which source prevails). **Gemma** writes it when selected and configured (`GEMINI_API_KEY`). The **rule-based drafter** writes the same structure from the Resolver's facts. Both are visible settings (Trust rules page) and the writer is named on every answer. If Gemma cannot answer, the answer says so and shows no value; there is no substitute text.
- **Critic** (`critic/nli_critic.py`, local model `cross-encoder/nli-deberta-v3-xsmall`): C1 citation check; C2 NLI cross-check of passages about the same rule; C3 split claims; C4 argue each claim (NLI with the claim as hypothesis against cited passages, other versions and a fresh corpus search); C5 date and scope; then a Judge with a verdict per claim.
- **Route**: the Critic passes the draft on (to the Resolver) or sends it back (to the Synthesizer, with the specific problems). After the Resolver decides, the draft's ruling is compared with the decision: a match is finalized, a mismatch goes back with the decision. A current passage outside the rule's own versions, of the same or higher authority, that contradicts the answer makes it UNRESOLVED and an escalation. A draft that keeps failing is reported as "not verified" and escalated; it is never shown as an answer. Revisions are capped (default 2, setting 0 to 3), so the loop cannot run forever.
- The Resolver stays deterministic and decides the value and the winner; nothing the Critic or Gemma says can change a value.

## Evidence (measured with the first order, Resolver before Synthesizer; see the note below)
| | Dev | Test |
|---|---|---|
| NLI says "contradiction" for two clauses of one rule with different values | 90.9% | 96.0% |
| NLI says "contradiction" for equal values / says "entailment" | 0% / 100% | 0% / 100% |
| Full workflow accuracy (Resolver + relevance gate alone) | 92.6% (91.4%) | 91.9% (90.3%) |
| Correct answers turned into escalations / wrong answers corrected | 0 / 2 | 2 / 8 |
| Clean drafts wrongly rejected / bad drafts caught (8 kinds) | 0% / 100% | 0% / 100% |
| Time per question (no Gemma) | 0.76 s median | 0.70 s median |

After the change to the order Retrieve, Synthesize, Critic, Resolver, only the dev split was re-run: accuracy 92.6% (unchanged), 166 of 175 answers verified, none correct turned into an escalation, 1.14 s median per question. The test split and the corrupted-draft evaluation were **not** re-run for the new order.

## Findings during the work (all fixed on dev)
- NLI calls unrelated sentences contradictory ("change fee USD 200" vs "cancellation fee USD 60"). A passage is only compared when it is the same rule, or a paragraph naming the whole topic and subject. Without this the Critic escalated 19 correct answers on dev.
- A withdrawn clause was not entailed by "has been withdrawn"; "is withdrawn with no replacement" is (99%).
- An exception answer needs its group in the claim ("For staff on probation, ...").

## Limits
- **Gemma was not run live** (no key in this environment). Its path is covered by tests with a fake client and a shape check. Gemma-written drafts still need the same dev evaluation.
- The bad drafts were made by the evaluation script and are blatant. Most value errors are caught by the citation check; NLI alone caught all 120/150 "extra unsupported claim" drafts and part of the stale and blended cases. A real model makes subtler errors.
- NLI is a small model. It is reliable on the corpus's plain clause wording and unproven on long real documents.
- After the test run, two fixes were made that were not re-scored: the "who" pattern in Analyze wrongly turned away "staff who are part-time" (1 of 370 test questions), and a harness crash on turned-away questions.
- Wrong-rule routing is still the largest error source. A claim about the wrong rule is supported by its own passage; the Critic cannot see that the rule is not what was asked (only the relevance gate partly does).
- Analyze's subject check made 3 of 370 test questions ask for a staff group they had named in other words, and its patterns are keyword rules.
