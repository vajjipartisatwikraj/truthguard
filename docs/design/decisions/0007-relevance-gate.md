# 0007: A relevance gate between retrieval and the Resolver

Status: Accepted  
Date: 2026-12-07

## Context
A user asked "What are the medical benefits offered?". The library has no such rule. The router always returns its closest rule, and the Resolver (correctly) reported the value of "paid sick leave allowance for Facilities staff": 10 calendar days. The answer was wrong and gave no useful reason. The existing minimum-score threshold had been left off because the dev split has only 3 "Not covered" questions, too few to calibrate it (AUC 0.60, rule required 0.85).

## Decision
Add `retrieval/relevance.py`. It compares the question **with its staff group, product and region removed** against the rule's **topic** (a first version compared against the whole rule card and was fooled by the subject). Three signals (topic similarity, topic words found in the question, the reranker score) go into a small logistic model. The cut-off was chosen on dev as "keep at least 98% of in-scope questions".
- Rejected questions become NOT_COVERED with the reason "The closest rule found was '...', which is not what you asked about."
- The answer card always shows the rule it used (or the closest rule found) and, when the gate is on, the topic match.
- On by default in the application (switch "Relevance check" on the Trust rules page). The evaluation scripts run without it, so the figures in `reports/` are unchanged.

## Evidence
New out-of-scope questions written by hand (`evaluation/oos_questions.py`: 40 for dev, 37 for test) plus the gold "Not covered" questions. Scored with `python -m truthguard.evaluation.eval_relevance`.

| | Kept in-scope | Out-of-scope rejected |
|---|---|---|
| Dev, fitted on dev | 169/172 (98.3%) | 24/43 (56%) |
| Dev, 5-fold cross-validated | 98.8% | 56% |
| **Test, scored once** | 357/363 (98.3%) | hand-written 23/37 (62%); gold "Not covered" 1/7 (14%) |

## Consequences
- About 6 in 363 in-scope test questions (1.7%) would now get "Not covered". Whether any of them was answered correctly before was not measured.
- It rejects roughly 60% of off-topic questions, not all. Near-topic questions ("extra bag fees" for a product with no baggage rule) pass because the topic exists.
- It does not catch a covered topic asked for a subject that has no rule (gold "Not covered": 1 of 7 caught). That needs a separate subject check.
- The light stemmer maps "allowances" and "allowance" to different forms. It is used on both sides and the gate was tuned with it; fixing it needs re-tuning and a fresh held-out set (the test split was already scored).
- The hand-written questions are my own wording, so the gate may be tuned to how I phrase out-of-scope questions. A set written by someone else would be a better test.
