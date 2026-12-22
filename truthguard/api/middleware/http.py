"""HTTP middleware: request id, security headers, CSRF guard, rate limit.

Pure ASGI-level wrappers via @app.middleware("http") so each concern is a short function.
"""
from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..core.security import CSRF_HEADER

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    # the built UI is same-origin, self-hosted font and scripts only
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                               "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
}


class SlidingWindow:
    """Per-client request counter. In-memory: fine for one process, replace with a shared store when scaling out."""

    def __init__(self):
        self.hits: dict = defaultdict(deque)

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        q, now = self.hits[key], time.monotonic()
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def install_middleware(app: FastAPI) -> None:
    limiter = SlidingWindow()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex[:12]
        path = request.url.path
        if path.startswith("/api"):
            client = request.client.host if request.client else "unknown"
            if not limiter.allow(client, request.app.state.settings.rate_limit_per_minute):
                return _reject(request, 429, "rate_limited", "Too many requests. Try again in a minute.")
            # A custom header cannot be added by a cross-site form or by a cross-origin request without CORS
            # approval, so requiring it on mutating calls blocks CSRF even though the cookie is sent automatically.
            if request.method in MUTATING and request.headers.get(CSRF_HEADER) != "1":
                return _reject(request, 403, "csrf", "Missing request header.")
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        response.headers["X-Request-ID"] = request.state.request_id
        if path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response


def _reject(request: Request, status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "request_id": request.state.request_id}})


def rate_limited(name: str, limit: int):
    """Dependency for routes that need a tighter limit than the global one (ask, upload, sign-in). Counters live on the app."""
    def dep(request: Request):
        limiters = request.app.state.__dict__.setdefault("_route_limiters", {})
        client = request.client.host if request.client else "unknown"
        if not limiters.setdefault(name, SlidingWindow()).allow(f"{name}:{client}", limit):
            from ..core.errors import ApiError
            raise ApiError(429, "rate_limited", "Too many requests. Try again in a minute.")
    return dep