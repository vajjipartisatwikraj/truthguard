# TruthGuard

Answers policy questions from versioned documents (policies, amendments, circulars, FAQs) and says "cannot resolve"
instead of guessing when sources conflict. Every answer carries sources, the rule applied, and a hash-chained
evidence passport.

## Layout

```
truthguard/                    Python package
  config.py                    paths, models, reference date
  ingestion/                   documents -> clauses, rules, metadata, links, stores        (python -m truthguard.ingestion)
  retrieval/                   query analysis, rule index, hybrid search, rule routing, version expansion
  resolver/                    decides which source wins (deterministic, no LLM)
  synthesizer/                 LLM phrases the decision as a cited answer; code verifies it
  critic/                      reviews the draft: defender, challenger, time/scope check, judge, revise loop
  baseline/                    naive RAG that TruthGuard is compared against
  audit/                       evidence passport and SHA-256 hash chain
  answering/                   chain.py: ties retriever -> resolver -> (critic) -> synthesizer -> status -> passport
  core/                        shared: LLM client, value comparison
  evaluation/                  scores every stage; reports/ builds the PDF and JSON reports
  api/                         FastAPI app: core/ (settings, security, database), middleware/, routers/, schemas/, services/
  devtools/                    Dev Mode backend (read-only, removable)
frontend/                      React + Vite + TypeScript, no UI library (src/ui, src/domain, src/features, src/dev-mode)
scripts/generate_corpus.py     builds the synthetic test corpus with seeded conflicts
tests/                         fast unit tests (no models or data needed)
corpus/                        generated documents and the answer key        (generated)
data/                          SQLite, vector index, graph, audit logs        (generated)
reports/                       PDF and JSON reports                           (generated)
```

## Pipeline

```
INGEST   parse -> clause chunks + rules -> metadata -> links -> mask personal data -> SQLite / FTS5 / Qdrant / graph
ANSWER   question -> retriever (rule routing + all versions) -> resolver -> synthesizer -> critic -> status -> passport
```

| Component | Package | Uses an LLM? |
|---|---|---|
| Parse scans | `ingestion` | RapidOCR; Gemma 4 as a fallback for pages OCR cannot read |
| Retriever | `retrieval` | No (bge-small embeddings, small cross-encoder) |
| Resolver | `resolver` | No |
| Synthesizer | `synthesizer` | Yes, optional (a fixed template is used if it fails) |
| Critic | `critic` | No (deterministic checks) |

## Setup

```
pip install -r requirements.txt
```

Set `GEMINI_API_KEY` in your shell for any LLM use (never put it in a file).

## Run

```
python scripts/generate_corpus.py --clean                       # corpus + answer key
python -m truthguard.ingestion corpus/documents --reset         # ingest everything
python -m truthguard.evaluation.eval_ingestion                  # score ingestion (all / dev / test)
python -m truthguard.evaluation.eval_retrieval --phase explore  # dev only: ablation and settings
python -m truthguard.evaluation.eval_retrieval --phase final    # scores the frozen choice once
python -m truthguard.evaluation.eval_answering --phase calibrate
python -m truthguard.evaluation.eval_answering --phase run --split dev --no-llm
python -m truthguard.evaluation.eval_answering --phase run --split test --no-llm   # once, last
python -m truthguard.evaluation.eval_critic --phase calibrate
python -m truthguard.evaluation.eval_critic --phase run --split dev
python -m truthguard.evaluation.eval_critic --phase run --split test               # once, last
python -m truthguard.evaluation.reports.ingestion_report        # reports/TruthGuard_Ingestion_Report.pdf
python -m truthguard.evaluation.reports.answering_report        # detailed and summary answering reports
pytest -q                                                       # unit tests
```

## Application (API + web UI)

Needs the ingested data above (`data/truthguard.db`, `data/qdrant`).

```
# 1. API (port 8000)
uvicorn truthguard.api.main:create_app --factory --port 8000

# 2a. UI for development (port 5173, proxies /api to 8000)
cd frontend && npm install && npm run dev

# 2b. or build the UI and let the API serve it from one address
cd frontend && npm run build          # then open http://127.0.0.1:8000
```

Sign-in is a choice of role with no password (end user, knowledge admin, auditor). This is a demo shortcut; the server still checks the role on every route. Fill the dashboards with a few questions: `python -m truthguard.api.seed`.

**Dev Mode** (read-only view of how each question, upload, escalation and rule change moved through the pipelines, plus the document graph): start the API with `DEV_MODE=1` and build the UI with `VITE_DEV_MODE=1` (`npm run dev:dev-mode` or `npm run build:dev-mode`). Without those two flags there is no Dev Mode code in the build. To remove it for good: delete `truthguard/devtools/`, `frontend/src/dev-mode/`, the `if settings.dev_mode:` block in `truthguard/api/main.py` and the `DevMode` lines in `frontend/src/App.tsx` and the navbar.

| Setting (environment) | Default | Meaning |
|---|---|---|
| `DEMO_AUTH` | `1` | Allow role sign-in without credentials. Set `0` and add real authentication before production |
| `TRUTHGUARD_JWT_SECRET` | random per start | Signs the session cookie. Set it to keep sessions across restarts |
| `COOKIE_SECURE` | `0` | Set `1` behind HTTPS (also hides the API docs) |
| `DEV_MODE` | `0` | Mounts the read-only Dev Mode API |
| `CORS_ORIGINS` | the Vite dev origins | Allowed browser origins |
| `RATE_LIMIT_PER_MINUTE` | `240` | Per client; ask 30/min, upload 10/min, sign-in 20/min |
| `MAX_UPLOAD_MB` | `25` | PDF, DOCX or TXT, checked by content as well as extension |
| `STATE_DIR` | `data/` | Where `app.db`, uploads, passports and traces are written |

Answers use the fixed template (no language model) in the application. Questions wait while an upload is being ingested (one engine thread, see `docs/design/decisions/0006-engine-thread-and-reload.md`).

Tests: `pytest -q` (the API tests need the API stopped, because the vector store allows one process) and `cd frontend && npm test`.

Design documents: `PRODUCT.md`, `DESIGN.md`, `docs/design/`.

## Evaluation protocol

All design choices are made on the `dev` split. The `test` split is scored once, last, with settings frozen. The
selection rules are written into the evaluators (`eval_retrieval.py`, `eval_critic.py`) before results are seen.
Details of what was measured, what failed and the limits are in `reports/`.

## Known limits
- Off-topic questions: a relevance gate (etrieval/relevance.py, decision 0007) turns about 60% of them into "Not covered" while keeping about 98% of in-scope questions. It does not catch a covered topic asked for a subject that has no rule. Run python -m truthguard.evaluation.eval_relevance for the figures.

- Rule, link and metadata extraction use patterns written for this corpus's wording; real documents need an LLM
  extraction layer (not built).
- The naive RAG baseline in the reported results is an extractive proxy; the LLM version is implemented but could
  not be run at scale (API quota).
- The Synthesizer text was not evaluated at scale. The status, value and sources do not depend on it.
