"""Dashboard login and the YouTube OAuth connection."""
from __future__ import annotations

import re
import secrets
import time
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, security, tiktok, youtube
from app.api.deps import ACTOR, DB
from app.config import get_settings
from app.models import Channel, PublishingRecord, Video
from app.orchestrator.base import AgentError

router = APIRouter(tags=["auth"])
PUBLIC_PATHS = {"/api/health", "/api/auth/login", "/api/auth/me", "/api/auth/logout",
                "/api/integrations/youtube/callback", "/api/integrations/tiktok/callback"}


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
def _channel_row(db: Session, c: Channel) -> dict:
    now = datetime.now(UTC)
    waiting = db.scalar(select(func.count()).select_from(Video).where(Video.channel_id == c.id,
                                                                     Video.scheduled_for > now)) or 0
    total = db.scalar(select(func.count()).select_from(PublishingRecord).where(
        PublishingRecord.channel_id == c.id, PublishingRecord.status == "uploaded")) or 0
    return {"id": c.id, "name": c.name, "external_channel_id": c.external_channel_id, "niche": c.niche,
            "enabled": c.enabled, "daily_upload_cap": c.daily_upload_cap, "publish_times": c.publish_times,
            "connected": bool(c.oauth_token_encrypted),
            "connected_at": c.oauth_connected_at.isoformat() if c.oauth_connected_at else None,
            "scheduled_videos": waiting, "uploaded_videos": total}


def _youtube_state(db: Session) -> dict:
    cfg = get_settings()
    chans = youtube.connected_channels(db)
    ch = chans[0] if chans else None
    return {"configured": bool(cfg.google_oauth_client_id and cfg.google_oauth_client_secret and cfg.secret_key),
            "missing": [n for n, v in (("GOOGLE_OAUTH_CLIENT_ID", cfg.google_oauth_client_id),
                                       ("GOOGLE_OAUTH_CLIENT_SECRET", cfg.google_oauth_client_secret),
                                       ("SECRET_KEY", cfg.secret_key)) if not v],
            "channels": [_channel_row(db, c) for c in chans],
            "connected": ch is not None, "channel_name": ch.name if ch else None,
            "connected_at": ch.oauth_connected_at.isoformat() if ch and ch.oauth_connected_at else None,
            "quota_used_today": youtube.quota_used_today(db), "quota_limit": youtube.DAILY_QUOTA,
            "uploads_left_today": max(0, youtube.DAILY_QUOTA - youtube.quota_used_today(db)) // youtube.COST["videos.insert"],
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
def youtube_disconnect(db: DB, channel_id: int | None = None):
    """Disconnect one channel. Without channel_id the first connected channel is disconnected."""
    ch = youtube.connected_channel(db, channel_id)
    youtube.disconnect(db, channel_id)
    audit.record(db, ACTOR, "youtube.disconnected", "channel", ch.id if ch else None)
    db.commit()
    return _youtube_state(db)


class ChannelPatch(BaseModel):
    niche: str | None = Field(default=None, max_length=200)
    enabled: bool | None = None
    daily_upload_cap: int | None = Field(default=None, ge=0, le=100)
    publish_times: list[str] | None = None
    clear_cap: bool = False      # set daily_upload_cap back to "no cap"
    clear_times: bool = False    # use the global publish slots again


@router.patch("/channels/{channel_id}")
def patch_channel(channel_id: int, body: ChannelPatch, db: DB):
    ch = db.get(Channel, channel_id)
    if ch is None:
        raise HTTPException(404, "Channel not found")
    if body.niche is not None:
        ch.niche = body.niche or None
    if body.enabled is not None:
        ch.enabled = body.enabled
    if body.clear_cap:
        ch.daily_upload_cap = None
    elif body.daily_upload_cap is not None:
        ch.daily_upload_cap = body.daily_upload_cap
    if body.clear_times:
        ch.publish_times = None
    elif body.publish_times is not None:
        for t in body.publish_times:
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
                raise HTTPException(422, "publish_times: use HH:MM values")
        ch.publish_times = sorted(set(body.publish_times))
    audit.record(db, ACTOR, "channel.updated", "channel", ch.id, **body.model_dump(exclude_none=True))
    db.commit()
    return _channel_row(db, ch)


# ------------------------------ TikTok ------------------------------------- #
def _tiktok_state(db: Session) -> dict:
    cfg = get_settings()
    chans = tiktok.connected_channels(db)
    missing = [n for n, v in (("TIKTOK_CLIENT_KEY", cfg.tiktok_client_key), ("TIKTOK_CLIENT_SECRET", cfg.tiktok_client_secret),
                              ("SECRET_KEY", cfg.secret_key)) if not v]
    rows = []
    for c in chans:
        recs = db.scalars(select(PublishingRecord).where(PublishingRecord.channel_id == c.id,
                                                         PublishingRecord.platform == "tiktok")).all()
        rows.append({"id": c.id, "name": c.name, "enabled": c.enabled,
                     "connected_at": c.oauth_connected_at.isoformat() if c.oauth_connected_at else None,
                     "posted": sum(r.status == "uploaded" for r in recs), "waiting": sum(r.status == "pending" for r in recs),
                     "failed": sum(r.status == "failed" for r in recs),
                     "last_error": next((r.error for r in sorted(recs, key=lambda r: r.id, reverse=True) if r.error), None)})
    return {"configured": not missing, "missing": missing, "connected": bool(chans), "channels": rows,
            "redirect_uri": cfg.tiktok_redirect_uri}


@router.get("/integrations/tiktok")
def tiktok_status(db: DB):
    return _tiktok_state(db)


@router.get("/integrations/tiktok/connect")
def tiktok_connect(db: DB):
    st = _tiktok_state(db)
    if not st["configured"]:
        raise HTTPException(409, "Set " + ", ".join(st["missing"]) + " in .env first")
    state = security.sign({"purpose": "tiktok", "nonce": secrets.token_urlsafe(8), "exp": int(time.time()) + 600})
    return {"url": tiktok.auth_url(state)}


@router.get("/integrations/tiktok/callback")
def tiktok_callback(db: DB, code: str | None = None, state: str | None = None, error: str | None = None):
    base = get_settings().dashboard_url.rstrip("/") + "/settings"
    data = security.verify(state)
    if error or not code or not data or data.get("purpose") != "tiktok":
        return RedirectResponse(f"{base}?tiktok=error&reason={error or 'invalid_state'}", status_code=303)
    try:
        ch = tiktok.connect(db, code)
    except (AgentError, RuntimeError) as e:
        db.rollback()
        return RedirectResponse(f"{base}?tiktok=error&reason={str(e)[:120]}", status_code=303)
    audit.record(db, ACTOR, "tiktok.connected", "channel", ch.id, channel=ch.name)
    db.commit()
    return RedirectResponse(f"{base}?tiktok=connected", status_code=303)


@router.post("/integrations/tiktok/disconnect")
def tiktok_disconnect(db: DB, channel_id: int | None = None):
    ch = tiktok.connected_channel(db, channel_id)
    tiktok.disconnect(db, channel_id)
    audit.record(db, ACTOR, "tiktok.disconnected", "channel", ch.id if ch else None)
    db.commit()
    return _tiktok_state(db)
