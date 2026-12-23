"""Dev Mode (backend). Read-only monitoring of how work moves through the pipelines.

Isolation contract:
  * the product never imports this package except in `api.main.create_app`, behind `settings.dev_mode`;
  * traces go to their own file, data/dev_traces.db;
  * the HTTP API is GET-only.
To remove Dev Mode for production: delete this folder, `frontend/src/dev-mode`, `tests/test_dev_isolation.py`'s dev checks,
and the `if settings.dev_mode:` block in `api/main.py`.
"""
from __future__ import annotations
import json
from functools import lru_cache
from pathlib import Path as FilePath

from fastapi import APIRouter, Depends, Path, Query, Request

from ..api.core.errors import not_found
from ..api.core.security import User, current_user
from .catalog import BY, COMPONENTS, PIPELINES
from .graph import GraphReader
from .store import TraceStore


class DevTracer:
    def __init__(self, store: TraceStore):
        self.store = store

    def record(self, kind, ref, title, steps, status="ok", summary=None) -> None:
        try:
            self.store.record(kind, ref, title, steps, status, summary)
        except Exception:                   # tracing must never break the product
            import logging
            logging.getLogger("truthguard.devtools").exception("could not record trace")


def build_router(store: TraceStore, graph: GraphReader) -> APIRouter:
    router = APIRouter(prefix="/api/dev", tags=["dev-mode (read-only)"])

    @router.get("/workflows")
    def workflows(kind: str = Query("", pattern=r"^(|ask|ingest|delete|escalation|config)$"), limit: int = Query(40, ge=1, le=200),
                  user: User = Depends(current_user)):
        return dict(items=store.list(kind or None, limit), counts=store.counts())

    @router.get("/workflows/{rid}")
    def workflow(rid: str = Path(pattern=r"^[0-9a-f]{12}$"), user: User = Depends(current_user)):
        out = store.get(rid)
        if not out:
            raise not_found("Workflow")
        return out

    @router.get("/pipelines")
    def pipelines(user: User = Depends(current_user)):
        return dict(pipelines=PIPELINES, components=COMPONENTS, by=BY)
    @router.get("/sample")
    def sample(user: User = Depends(current_user)):
        """A real question run, recorded once and shipped with Dev Mode, so the replay can be learned on an empty install."""
        return _sample()

    @router.get("/graph")
    def document_graph(user: User = Depends(current_user)):
        return graph.get()

    return router


@lru_cache(maxsize=1)
def _sample() -> dict:
    return json.loads((FilePath(__file__).parent / "sample_run.json").read_text(encoding="utf-8"))
def setup_dev_mode(settings):
    store = TraceStore(settings.data_dir / "dev_traces.db")
    return DevTracer(store), build_router(store, GraphReader(settings.engine.db_path))
