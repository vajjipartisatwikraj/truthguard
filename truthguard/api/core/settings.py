"""Runtime settings, read once from environment variables.

Nothing secret has a default: if TRUTHGUARD_JWT_SECRET is unset a random secret is made for this process
(sessions then end when the server restarts). No key is ever written to a file.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from ...config import ROOT, Config


def _flag(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    engine: Config = field(default_factory=Config)
    demo_auth: bool = field(default_factory=lambda: _flag("DEMO_AUTH", "1"))       # sign in by choosing a role, no credentials
    dev_mode: bool = field(default_factory=lambda: _flag("DEV_MODE", "0"))         # mounts the read-only Dev Mode API
    jwt_secret: str = field(default_factory=lambda: os.environ.get("TRUTHGUARD_JWT_SECRET") or secrets.token_urlsafe(48))
    session_hours: int = field(default_factory=lambda: _int("SESSION_HOURS", 8))
    cookie_secure: bool = field(default_factory=lambda: _flag("COOKIE_SECURE", "0"))   # set to 1 behind HTTPS
    cors_origins: list = field(default_factory=lambda: [
        o.strip() for o in os.environ.get(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()])
    rate_limit_per_minute: int = field(default_factory=lambda: _int("RATE_LIMIT_PER_MINUTE", 240))
    max_upload_mb: int = field(default_factory=lambda: _int("MAX_UPLOAD_MB", 25))
    eager_engine: bool = field(default_factory=lambda: _flag("EAGER_ENGINE", "1"))   # load models at start-up
    state_dir: Path | None = None             # where app.db, uploads, passports and traces live (default: the engine data dir)
    frontend_dist: Path = field(default_factory=lambda: Path(os.environ.get("FRONTEND_DIST", ROOT / "frontend" / "dist")))

    def __post_init__(self):
        self.state_dir = Path(self.state_dir or os.environ.get("STATE_DIR") or self.engine.data_dir)

    @property
    def data_dir(self) -> Path:
        return self.state_dir

    @property
    def app_db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"          # outside the web root; never served

    @property
    def passports_path(self) -> Path:
        return self.data_dir / "audit" / "passports_app.jsonl"

    @property
    def config_audit_path(self) -> Path:
        return self.data_dir / "audit" / "config_changes.jsonl"
