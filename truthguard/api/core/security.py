"""Session and role checks.

Demo sign-in (DEMO_AUTH=1) issues a signed session for a chosen role without credentials. This is a deliberate MVP
shortcut and must be replaced by real authentication before production. Everything after sign-in is real:
the session is a signed JWT in an HttpOnly, SameSite=Strict cookie, and every route checks the role on the server.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Literal

import jwt
from fastapi import Depends, Request

from .errors import ApiError

Role = Literal["end_user", "admin", "auditor"]
ROLES: tuple = ("end_user", "admin", "auditor")
ROLE_LABEL = {"end_user": "End user", "admin": "Knowledge admin", "auditor": "Auditor"}
COOKIE = "tg_session"
CSRF_HEADER = "x-truthguard-csrf"
ALGORITHM = "HS256"


@dataclass(frozen=True)
class User:
    id: str
    role: str
    name: str


def user_for_role(role: str) -> User:
    return User(id=f"demo-{role}", role=role, name=f"Demo {ROLE_LABEL[role].lower()}")


def issue_token(secret: str, role: str, hours: int) -> str:
    now = int(time.time())
    return jwt.encode({"sub": f"demo-{role}", "role": role, "iat": now, "exp": now + hours * 3600}, secret, algorithm=ALGORITHM)


def read_token(secret: str, token: str) -> User | None:
    try:
        claims = jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub", "role"]})
    except jwt.PyJWTError:
        return None
    role = claims.get("role")
    return user_for_role(role) if role in ROLES else None


def current_user(request: Request) -> User:
    token = request.cookies.get(COOKIE)
    user = read_token(request.app.state.settings.jwt_secret, token) if token else None
    if user is None:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    return user


def require_roles(*roles: str) -> Callable:
    """Dependency factory: the route is only reachable by these roles."""
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "forbidden", "Your role cannot do this.")
        return user
    return dep
