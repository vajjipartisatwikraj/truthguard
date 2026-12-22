from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from ...config import REFERENCE_DATE
from ..core.errors import ApiError
from ..core.security import COOKIE, ROLE_LABEL, User, current_user, issue_token
from ..middleware.http import rate_limited
from ..schemas.models import DemoLogin

router = APIRouter(prefix="/api", tags=["auth"])


@router.get("/config")
def public_config(request: Request) -> dict:
    """What the UI needs before sign-in."""
    s = request.app.state.settings
    return dict(demo_auth=s.demo_auth, dev_mode=s.dev_mode, reference_date=str(REFERENCE_DATE),
                roles=[dict(role=r, label=l) for r, l in ROLE_LABEL.items()])


@router.post("/auth/demo-login", dependencies=[Depends(rate_limited("login", 20))])
def demo_login(body: DemoLogin, request: Request, response: Response) -> dict:
    s = request.app.state.settings
    if not s.demo_auth:
        raise ApiError(404, "not_found", "Demo sign-in is switched off.")
    response.set_cookie(COOKIE, issue_token(s.jwt_secret, body.role, s.session_hours), max_age=s.session_hours * 3600,
                        httponly=True, samesite="strict", secure=s.cookie_secure, path="/")
    return dict(role=body.role, label=ROLE_LABEL[body.role])


@router.post("/auth/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(COOKIE, path="/")
    return dict(ok=True)


@router.get("/auth/me")
def me(user: User = Depends(current_user)) -> dict:
    return dict(id=user.id, role=user.role, name=user.name, label=ROLE_LABEL[user.role])
