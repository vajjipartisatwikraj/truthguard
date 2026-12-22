"""The only thing the product code knows about tracing: a no-op recorder with a fixed shape.

Dev Mode (truthguard/devtools) supplies a real recorder when DEV_MODE=1 and the app factory injects it. Nothing in the
product imports devtools, so deleting that package, the dev router and frontend/src/dev-mode removes Dev Mode entirely.
"""
from __future__ import annotations

from typing import Optional, Protocol


class Tracer(Protocol):
    def record(self, kind: str, ref: str, title: str, steps: list, status: str = "ok", summary: Optional[dict] = None) -> None:
        """Store a workflow (kind: ask | ingest | escalation | config). A repeated `ref` appends steps to the same workflow."""


class NullTracer:
    def record(self, kind: str, ref: str, title: str, steps: list, status: str = "ok", summary: Optional[dict] = None) -> None:
        return None


def step(key: str, title: str, detail: Optional[dict] = None, status: str = "ok", ms: Optional[float] = None) -> dict:
    """One pipeline step. status: ok | warn | fail | skipped."""
    return dict(key=key, title=title, status=status, duration_ms=None if ms is None else round(float(ms), 1), detail=detail or {})
