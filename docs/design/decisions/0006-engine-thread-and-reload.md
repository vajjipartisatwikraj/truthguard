# 0006: One engine thread; ingestion restarts the engine

Status: Accepted  
Date: 2026-12-06

## Context
The answering engine keeps SQLite connections (not thread-safe) and a local Qdrant client (one per folder). The API serves several requests at once and must also ingest uploads.

## Decision
- All engine work (questions, register, ingestion) runs on one dedicated worker thread, in order. Request handlers `await` it.
- An upload is saved and a job is queued. The worker closes the engine (freeing the vector store), runs `ingest_paths`, then starts the engine again, so caches (rule cards, links) are rebuilt.
- Trust rule changes rebuild only the Resolver and Critic (no models reload).

## Consequences
- Questions wait while a document is being ingested (seconds for text, longer for scans). The upload dialog says so.
- One process only. Scaling out needs a shared vector server and a job queue.
- Rejected: patching `Store`/`Retriever` to share clients (more change in the engine for the same result).
