"""FastAPI application factory.

    uvicorn truthguard.api.main:create_app --factory --port 8000     (DEMO_AUTH=1 by default; DEV_MODE=1 adds the read-only Dev Mode API)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .core.database import AppDb
from .core.errors import ApiError, install_error_handlers
from .core.settings import Settings
from .middleware.http import install_middleware
from .routers import auth, work
from .services.documents import DocumentService
from .services.engine import EngineService
from .services.insight import DashboardService, PassportService
from .services.questions import EscalationService, QuestionService
from .services.tracing import NullTracer
from .services.trust import TrustService

log = logging.getLogger("truthguard.api")


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings()

    # Dev Mode is the only optional part. It is imported here and nowhere else, so removing it is a deletion of
    # truthguard/devtools and frontend/src/dev-mode, plus these four lines.
    tracer, dev_router = NullTracer(), None
    if settings.dev_mode:
        from ..devtools import setup_dev_mode
        tracer, dev_router = setup_dev_mode(settings)

    db = AppDb(settings.app_db_path)
    trust = TrustService(settings, db, tracer)
    engine = EngineService(settings, trust, tracer)
    escalations = EscalationService(db, tracer)
    passports = PassportService(settings)
    svc = SimpleNamespace(
        db=db, trust=trust, engine=engine, escalations=escalations, passports=passports,
        questions=QuestionService(db, engine, escalations, tracer), documents=DocumentService(settings, db, engine),
        dashboard=DashboardService(settings, db, engine, passports, trust))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.eager_engine:
            engine.warm_up()                  # load models in the background; requests queue behind it
        yield
        engine.shutdown()

    app = FastAPI(title="TruthGuard API", version="1.0", lifespan=lifespan, docs_url="/api/docs" if not settings.cookie_secure else None,
                  redoc_url=None, openapi_url="/api/openapi.json" if not settings.cookie_secure else None)
    app.state.settings, app.state.svc = settings, svc
    install_error_handlers(app)
    install_middleware(app)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type", "X-TruthGuard-CSRF"])
    app.include_router(auth.router)
    app.include_router(work.router)
    if dev_router is not None:
        app.include_router(dev_router)

    @app.get("/api/health", tags=["health"])
    async def health(request: Request) -> dict:
        eng = request.app.state.svc.engine
        return dict(status="ok" if eng.ready or not eng.error else "degraded", engine_ready=eng.ready, engine_error=eng.error)

    _serve_frontend(app, settings)
    return app


def _serve_frontend(app: FastAPI, settings: Settings) -> None:
    """Serve the built UI from the same origin (so the session cookie is first-party)."""
    dist = settings.frontend_dist
    if not (dist / "index.html").exists():
        return
    from fastapi.staticfiles import StaticFiles
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise ApiError(404, "not_found", "No such endpoint.")
        target = (dist / path).resolve()
        if path and target.is_file() and dist.resolve() in target.parents:      # a real file inside dist (never outside)
            return FileResponse(target)
        return FileResponse(dist / "index.html")
