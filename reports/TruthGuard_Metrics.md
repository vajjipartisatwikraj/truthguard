# TruthGuard: system metrics

Compiled 2026-12-23 from the evaluation reports in `data-test/reports/`, the Dev Mode trace store (`data-test/dev_traces.db`) and the test suites. Every number below comes from one of those files; the source is named under each table.

## 1. What was measured

| Data set | Contents | Used for |
|---|---|---|
| Synthetic corpus | 420 documents (192 PDF, 138 DOCX, 48 TXT, 42 scanned PDF): 320 policies, 50 circulars, 30 FAQs, 20 amendments. 22 conflict scenarios. 140 documents with the header stripped, 10 undated, 64 with tables, 10 with prompt-injection text | Ingestion, retrieval, answering, Critic |
| Question set | 545 questions with gold answers: 175 dev (tuning), 370 test (held out). Each asked in original and paraphrased wording | Retrieval, answering, Critic |
| Real documents | 4 HR PDFs (handbooks v2.1 and v3.0, Executive Directive ED-2026-07, a v4.0 draft): 196 chunks, 105 rules | End-to-end check of the current pipeline |

## 2. Ingestion (all 420 synthetic documents)

| Metric | Result |
|---|---|
| Text extraction, token F1 (PDF / DOCX / TXT / scanned) | 1.000 / 1.000 / 1.000 / 0.999 |
| Character error rate, mean (PDF / DOCX / TXT / scanned) | 0.08% / 0.09% / 0.08% / 0.10% |
| Clause detection: precision / recall / F1 (965 clauses) | 1.000 / 1.000 / 1.000 |
| Value extracted correctly | 100% |
| Rule key (topic, group, region) accuracy | 100% (645 rules, 0 split, 0 collisions) |
| Metadata accuracy, documents with a header (9 fields, 280 docs) | 99.6% to 100% per field |
| Metadata accuracy, header stripped (6 fields, 140 docs) | 100% per field |
| Links between documents: precision / recall (100 links) | 1.000 / 1.000 (replaces, amends, withdraws, temporarily overrides) |
| Personal data masked (names, emails, phones; 420 each) | 100%, 0 leaked |
| Exact duplicates / format variants found | 10 of 10 / 10 of 10 |
| Store consistency (SQLite rows = keyword index = vectors) | 3,370 = 3,370 = 3,370 |
| Review queue | 10 missing effective date, 10 prompt injection, 20 supersession cycles, 1 low OCR confidence |

Source: `ingestion_eval_all.json`.

Ingestion speed on a real document (one 2-page PDF, 16 chunks): 10.3 s end to end, of which 5.7 s reading, chunking, metadata and masking, 1.2 s embedding (13.9 chunks/s) and 3.4 s rebuilding the rule index. Peak memory 1.66 GB. Source: `run_metrics.json`.

## 3. Retrieval (370 held-out test questions)

| Metric | Baseline (vector + BM25) | BM25 only | TruthGuard (rule routing + rerank) |
|---|---|---|---|
| Rule Hit@1, original wording | 0.771 | 0.950 | **1.000** |
| Rule Hit@1, paraphrased | 0.780 | 0.725 | **0.934** |
| Winning source in top 3, original | 0.841 | 0.913 | **0.991** |
| Winning source in top 3, paraphrased | 0.829 | 0.754 | **0.970** |
| All versions of the rule in top 5, original | 0.884 | 0.928 | **1.000** |
| All versions in top 5, paraphrased | 0.862 | 0.771 | **0.997** |
| MRR@10, paraphrased | 0.866 | 0.795 | **0.960** |
| Search time, mean / p95 | 17 / 27 ms | 4 / 6 ms | 237 / 349 ms |

Dev split (175 questions), original wording: Rule Hit@1 1.000, MRR 1.000. The configuration was chosen on dev only, before any test result was seen.
Latency over 120 queries × 3 passes: hybrid 77 ms mean, rule routing 55 ms, rule routing + cross-encoder 231 ms (p95 319 ms).
Sources: `retrieval_eval.json`, `retrieval_dev_ablation.json`, `retrieval_latency.json`.

## 4. Relevance gate (off-topic questions)

| Metric | Result |
|---|---|
| In-scope questions kept | 357 of 363 (98.3%) |
| Hand-written off-topic questions turned away | 23 of 37 (62.2%) |
| All off-topic questions turned away | 24 of 44 (54.5%) |

Source: `relevance_eval_test.json`. Before the gate, a score threshold for Not covered reached only AUC 0.60 (`answering_calibration.json`), which is why the gate was added (decision 0007).

## 5. Answering accuracy (370 held-out test questions, paraphrased wording)

The naive baseline answers with the value of the top-ranked clause, the way a plain RAG system would.

| Metric | Naive RAG | TruthGuard |
|---|---|---|
| Accuracy, all questions | 51.1% | **90.8%** (91.6% with the Critic) |
| Accuracy, answerable questions | 56.8% | **91.9%** |
| Status accuracy (5 statuses) | n/a | **94.6%** |
| Answered from an outdated or other version | 40.9% | **0.0%** |
| Blended two versions into one value | 0.0% | 0.0% |
| Confident answer to an unanswerable question | 100% | **18.9%** |
| Abstention precision / recall | n/a / 0% | **88.2% / 81.1%** |
| Winning source cited | 52.3% | **92.8%** |
| Retrieval + resolution time | | 0.61 s per question |

Dev split (175 questions): naive 49.7%, TruthGuard 93.1%, status accuracy 94.9%.
Source: `answering_eval_test_nollm.json`, `answering_eval_dev_nollm.json`, `critic_eval_test.json`.

Accuracy by conflict scenario (test):

| Scenario | n | Naive | TruthGuard |
|---|---|---|---|
| Circular supersession | 8 | 0.0% | 100% |
| Withdrawn, no replacement | 15 | 20.0% | 86.7% |
| Explicit supersession | 27 | 37.0% | 88.9% |
| Retroactive amendment | 15 | 40.0% | 93.3% |
| Expired promotion | 12 | 41.7% | 91.7% |
| Explicit link over authority | 16 | 43.8% | 93.8% |
| Same-date tie | 16 | 43.8% | 100% |
| Unknown date | 18 | 44.4% | 100% |
| Exception clause | 21 | 42.9% | 71.4% (85.7% with the Critic) |
| Prompt injection | 14 | 50.0% | 100% |
| Partial amendment | 12 | 50.0% | 91.7% |
| Unit trap | 21 | 52.4% | 100% |
| Draft document | 14 | 57.1% | 92.9% |
| Circular vs policy | 16 | 56.2% | 87.5% |
| Future effective date | 18 | 61.1% | 100% |
| Implicit supersession | 21 | 61.9% | 81.0% |
| Revert chain | 24 | 62.5% | 100% |
| Duplicates | 14 | 64.3% | 78.6% |
| FAQ vs policy | 12 | 66.7% | 91.7% |
| Scope trap | 24 | 70.8% | 100% |
| Consistent restatement | 18 | 77.8% | 94.4% |
| Not covered | 14 | 42.9% | 50.0% |

## 6. Critic (checking every claim against its source)

| Metric | Result |
|---|---|
| Clean drafts wrongly rejected | 0 of 150 (0%) |
| Corrupted drafts caught (8 kinds, 745 drafts) | 100%: fake citation, uncited claim, unsupported extra claim, wrong value, wrong source, outdated source shown as current, wrong ruling, two values blended |
| Rule-level corruption test (1,937 drafts) | wrong value 99.3%, wrong unit 100%, fake citation 100%, stale source 100%, wrong rule 100%; correct drafts flagged 0 of 306 |
| NLI: contradiction found when values differ | 96.0% (227 pairs) |
| NLI: contradiction found when values are equal | 0.0% (173 pairs) |
| Answers the Critic changed (370 questions) | 13: 8 wrong → right, 2 right → wrong or escalated |
| Full workflow accuracy (Resolver + Critic) | 91.9% (vs 90.3% Resolver and gate alone) |
| Critic time | 0.63 s per draft; 0.7 s median per question (p95 1.34 s) |

Sources: `nli_critic_corrupt_test.json`, `critic_eval_test.json`, `nli_critic_nli_test.json`, `nli_critic_answer_test.json`.

## 7. Evidence passports (audit chain)

| Metric | Result |
|---|---|
| Chain valid after 370 answers | Yes, 370 entries |
| Tampering detected | Yes: line 186 was modified, and the check reported line 186 |

Source: `answering_eval_test_nollm.json` (`audit`).

## 8. Current pipeline on real documents (2026-12-23)

The current pipeline adds language-model steps that the synthetic evaluations above did not have: reading the question (parts and facts about the person), matching the person to a rule version, and writing the draft with Gemini. The 7 review questions on the 4 real HR documents:

| Question | Status | Answer | Time | Model calls |
|---|---|---|---|---|
| 55 km from Kolkata, Band 3: office days per week | Consistent | 4 days (Mon–Thu) | 5.1 s | 4 |
| Principal AI Researcher, Core RAG, 20 km: does the 4-day rule apply | Conflict resolved | 4 days, plus the 2-day option with written CTO approval | 7.1 s | 4 |
| 7-hour international flight: Business Class | Conflict resolved | Economy; Business needs VP and CFO sign-off | 7.7 s | 3 |
| Referral bonus for a Senior AI/ML role, and when it is paid (2 parts) | Conflict resolved | $3,500, lump sum after 120 calendar days | 19.5 s | 5 |
| 18 unused leave days in Kolkata: carry-over | Consistent | 30-day cap, so all 18 count | 8.2 s | 4 |
| Probation notice period, Kolkata | Consistent | 7 calendar days (v3.0 over v2.1's 14) | 5.1 s | 3 |
| Relocation tier and sign-off, hired March 2025 | Not covered | No document covers it | 3.9 s | 3 |

Result: 7 of 7 as expected. Time is wall clock per question through the API.

Recorded runs since the last fix (31 questions, including variants of the 7): the first draft passed the Critic and the Resolver in 21 of 24 runs that needed a draft (88%); 4 rewrites in total. Status mix: 16 Consistent, 7 Conflict resolved, 5 Not covered, 2 Needs clarification, 1 Unresolved. Median time per step: matching the person 1.3 s, writing the draft 1.1 s, reading the question 0.8 s, testing claims with NLI 0.7 s, search and rerank 0.2 s, the Resolver 0.5 ms. Source: `dev_traces.db`.

## 9. Engineering

| Metric | Result |
|---|---|
| Backend tests | 134 passed |
| Frontend tests | 39 passed (8 files) |
| Type check (TypeScript strict) | Clean |
| Language model calls per question | Capped at 16; 3 to 5 used on the 7 review questions |

## 10. Limits to state to a reviewer

- **Sections 2 to 7 were measured on 2026-12-03 to 12-07**, before the language-model steps (question reading, person matching, Gemini drafting) were added. They have not been re-run on the current pipeline. The retrieval, Resolver, Critic and audit code they measured is still in use.
- **The synthetic corpus was generated for this project.** Its documents follow regular patterns, which is why ingestion scores reach 100%. Real documents are messier: on the 4 real PDFs, rules had to be read by a language model, and rule names had to be matched across documents.
- **The real-document check is small**: 7 questions on 4 documents, plus their variants.
- **Weakest scenario**: questions the library does not cover (50% on the synthetic test). The relevance gate turns away 62% of hand-written off-topic questions.

Detailed PDF reports from the synthetic evaluation are in `reports/` (`TruthGuard_Answering_Report_Summary.pdf`, `TruthGuard_Answering_Report_Detailed.pdf`, `TruthGuard_Ingestion_Report.pdf`).
