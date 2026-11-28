"""Dashboard login and the YouTube OAuth connection."""
from __future__ import annotations

import secrets
import time

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import audit, security, youtube
from app.api.deps import ACTOR, DB
from app.config import get_settings
from app.orchestrator.base import AgentError

router = APIRouter(tags=["auth"])
PUBLIC_PATHS = {"/api/health", "/api/auth/login", "/api/auth/me", "/api/auth/logout",
                "/api/integrations/youtube/callback"}


def require_user(request: Request) -> None:
    """App-wide dependency: when a dashboard password is set, every API call needs a session."""
    if not security.auth_enabled() or request.url.path in PUBLIC_PATHS:
        return
    if security.verify(request.cookies.get(security.COOKIE)) is None:
        raise HTTPException(401, "Login required")


class Login(BaseModel):
    password: str


@router.get("/auth/me")
def me(request: Request):
    enabled = security.auth_enabled()
    return {"auth_enabled": enabled,
            "logged_in": (not enabled) or security.verify(request.cookies.get(security.COOKIE)) is not None,
            "secret_key_set": bool(get_settings().secret_key)}


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db: DB):
    if not security.auth_enabled():
        return {"ok": True}
    client = request.client.host if request.client else "unknown"
    try:
        ok = security.check_password(body.password, client)
    except PermissionError as e:
        raise HTTPException(429, str(e)) from e
    if not ok:
        audit.record(db, "anonymous", "auth.login_failed", "user", None, client=client)
        db.commit()
        raise HTTPException(401, "Wrong password")
    response.set_cookie(security.COOKIE, security.new_session(), max_age=security.SESSION_DAYS * 86400,
                        httponly=True, samesite="lax", secure=get_settings().dashboard_url.startswith("https://"))
    audit.record(db, ACTOR, "auth.login", "user", None, client=client)
    db.commit()
    return {"ok": True}


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(security.COOKIE)
    return {"ok": True}


# ------------------------------ YouTube ------------------------------------ #
def _youtube_state(db: Session) -> dict:
    cfg = get_settings()
    ch = youtube.connected_channel(db)
    return {"configured": bool(cfg.google_oauth_client_id and cfg.google_oauth_client_secret and cfg.secret_key),
            "missing": [n for n, v in (("GOOGLE_OAUTH_CLIENT_ID", cfg.google_oauth_client_id),
                                       ("GOOGLE_OAUTH_CLIENT_SECRET", cfg.google_oauth_client_secret),
                                       ("SECRET_KEY", cfg.secret_key)) if not v],
            "connected": ch is not None, "channel_name": ch.name if ch else None,
            "connected_at": ch.oauth_connected_at.isoformat() if ch and ch.oauth_connected_at else None,
            "quota_used_today": youtube.quota_used_today(db), "quota_limit": youtube.DAILY_QUOTA,
            "redirect_uri": cfg.google_oauth_redirect_uri}


@router.get("/integrations/youtube")
def youtube_status(db: DB):
    return _youtube_state(db)


@router.get("/integrations/youtube/connect")
def youtube_connect(db: DB):
    st = _youtube_state(db)
    if not st["configured"]:
        raise HTTPException(409, "Set " + ", ".join(st["missing"]) + " in .env first")
    state = security.sign({"purpose": "youtube", "nonce": secrets.token_urlsafe(8), "exp": int(time.time()) + 600})
    return {"url": youtube.auth_url(state)}


@router.get("/integrations/youtube/callback")
def youtube_callback(db: DB, code: str | None = None, state: str | None = None, error: str | None = None):
    base = get_settings().dashboard_url.rstrip("/") + "/settings"
    data = security.verify(state)
    if error or not code or not data or data.get("purpose") != "youtube":
        return RedirectResponse(f"{base}?youtube=error&reason={error or 'invalid_state'}", status_code=303)
    try:
        ch = youtube.connect(db, code)
    except (AgentError, RuntimeError) as e:
        db.rollback()
        return RedirectResponse(f"{base}?youtube=error&reason={str(e)[:120]}", status_code=303)
    audit.record(db, ACTOR, "youtube.connected", "channel", ch.id, channel=ch.name)
    db.commit()
    return RedirectResponse(f"{base}?youtube=connected", status_code=303)


@router.post("/integrations/youtube/disconnect")
def youtube_disconnect(db: DB):
    youtube.disconnect(db)
    audit.record(db, ACTOR, "youtube.disconnected", "channel", None)
    db.commit()
    return _youtube_state(db)
