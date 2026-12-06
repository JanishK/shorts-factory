"""YouTube Data API: OAuth connection, resumable uploads and quota tracking.

Uses only the official endpoints with the operator's own OAuth client.
Tokens are stored encrypted on the channel row and never returned by the API.
"""
from __future__ import annotations

import time
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import security
from app.config import get_settings
from app.models import ApiUsage, Channel, PublishingRecord, User, VideoAnalytics
from app.orchestrator.base import BudgetExceeded, PermanentError, TransientError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
SCOPES = ("https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/yt-analytics.readonly")
DAILY_QUOTA = 10_000
COST = {"videos.insert": 1600, "channels.list": 1, "videos.list": 1}
CHUNK = 8 * 1024 * 1024
EDUCATION_CATEGORY = "27"


def _client() -> httpx.Client:
    return httpx.Client(timeout=120)


# ------------------------------- quota ------------------------------------- #
QUOTA_TZ = ZoneInfo("America/Los_Angeles")  # YouTube resets the daily quota at midnight Pacific time


def quota_day():
    """The quota day we are in. Counting by UTC date would block uploads for hours after YouTube's reset."""
    return datetime.now(QUOTA_TZ).date()


def quota_used_today(db: Session) -> int:
    today = quota_day()
    return int(db.scalar(select(func.coalesce(func.sum(ApiUsage.units), 0)).where(
        ApiUsage.day == today, ApiUsage.service == "youtube")) or 0)


def spend_quota(db: Session, operation: str) -> None:
    units = COST[operation]
    used = quota_used_today(db)
    if used + units > DAILY_QUOTA:
        raise BudgetExceeded(f"YouTube API quota for today would be exceeded ({used}+{units} of {DAILY_QUOTA} units)")
    db.add(ApiUsage(day=quota_day(), service="youtube", operation=operation, units=units))
    db.flush()


# ------------------------------- OAuth ------------------------------------- #
def auth_url(state: str) -> str:
    cfg = get_settings()
    q = {"client_id": cfg.google_oauth_client_id, "redirect_uri": cfg.google_oauth_redirect_uri, "response_type": "code",
         "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent select_account", "include_granted_scopes": "true",
         "state": state}
    return f"{AUTH_URL}?{urllib.parse.urlencode(q)}"


def _token_request(data: dict) -> dict:
    cfg = get_settings()
    with _client() as c:
        r = c.post(TOKEN_URL, data={"client_id": cfg.google_oauth_client_id,
                                    "client_secret": cfg.google_oauth_client_secret, **data})
    if r.status_code >= 500:
        raise TransientError(f"Google token endpoint returned {r.status_code}")
    if r.status_code != 200:
        err = r.json().get("error", r.status_code)
        if err == "invalid_grant":
            raise PermanentError("YouTube access expired or was revoked (invalid_grant). Reconnect YouTube in Settings. "
                                 "If this repeats every ~7 days, move the Google OAuth consent screen from Testing to Production.")
        raise PermanentError(f"Google refused the token request: {err}")
    tok = r.json()
    tok["expires_at"] = int(time.time()) + int(tok.get("expires_in", 3600)) - 60
    return tok


def connect(db: Session, code: str) -> Channel:
    """Exchange the authorisation code, read the channel and store the token encrypted."""
    tok = _token_request({"code": code, "grant_type": "authorization_code",
                          "redirect_uri": get_settings().google_oauth_redirect_uri})
    if "refresh_token" not in tok:
        raise PermanentError("Google did not return a refresh token; remove the app's access in your Google account and connect again")
    with _client() as c:
        r = c.get(f"{API}/channels", params={"part": "snippet", "mine": "true"},
                  headers={"Authorization": f"Bearer {tok['access_token']}"})
    r.raise_for_status()
    items = r.json().get("items", [])
    if not items:
        raise PermanentError("This Google account has no YouTube channel")
    spend_quota(db, "channels.list")
    # Reconnecting a channel we already know updates it; a new channel is added next to the others.
    # A placeholder row that was never connected (the seeded one) is used for the first channel.
    ext = items[0]["id"]
    ch = db.scalar(select(Channel).where(Channel.platform == "youtube", Channel.external_channel_id == ext))
    if ch is None:
        ch = db.scalar(select(Channel).where(Channel.platform == "youtube", Channel.external_channel_id.is_(None),
                                             Channel.oauth_token_encrypted.is_(None)).order_by(Channel.id).limit(1))
    if ch is None:
        user = db.scalar(select(User).order_by(User.id).limit(1))
        ch = Channel(user_id=user.id, name=items[0]["snippet"]["title"], platform="youtube")
        db.add(ch)
    ch.name, ch.external_channel_id = items[0]["snippet"]["title"], items[0]["id"]
    ch.oauth_token_encrypted = security.encrypt({k: tok[k] for k in ("access_token", "refresh_token", "expires_at")})
    ch.oauth_connected_at = datetime.now(UTC)
    db.flush()
    return ch


def connected_channels(db: Session, *, only_enabled: bool = False) -> list[Channel]:
    q = select(Channel).where(Channel.platform == "youtube", Channel.oauth_token_encrypted.is_not(None))
    if only_enabled:
        q = q.where(Channel.enabled.is_(True))
    return list(db.scalars(q.order_by(Channel.id)))


def connected_channel(db: Session, channel_id: int | None = None) -> Channel | None:
    """The given connected channel, or the first connected one."""
    chans = connected_channels(db)
    if channel_id is not None:
        return next((c for c in chans if c.id == channel_id), None)
    return chans[0] if chans else None


def access_token(db: Session, channel: Channel | None = None) -> tuple[Channel, str]:
    ch = channel or connected_channel(db)
    if ch is None or not ch.oauth_token_encrypted:
        raise PermanentError("YouTube is not connected. Connect it in Settings.")
    tok = security.decrypt(ch.oauth_token_encrypted)
    if tok["expires_at"] <= time.time():
        fresh = _token_request({"refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
        tok = {**tok, "access_token": fresh["access_token"], "expires_at": fresh["expires_at"]}
        ch.oauth_token_encrypted = security.encrypt(tok)
        db.flush()
    return ch, tok["access_token"]


def disconnect(db: Session, channel_id: int | None = None) -> None:
    """Disconnect one channel (or the first one when no id is given)."""
    ch = connected_channel(db, channel_id)
    if ch is None:
        return
    try:
        tok = security.decrypt(ch.oauth_token_encrypted)
        with _client() as c:
            c.post(REVOKE_URL, data={"token": tok["refresh_token"]})
    except Exception:  # noqa: BLE001 - clearing locally matters more than the revoke call
        pass
    ch.oauth_token_encrypted, ch.oauth_connected_at = None, None
    # YouTube API Services policy: data obtained through the API must be deleted when
    # the user revokes access. Analytics rows are the only YouTube API data we keep;
    # only this channel's rows go.
    db.flush()
    if connected_channels(db):
        vids = select(PublishingRecord.video_id).where(PublishingRecord.channel_id == ch.id)
        db.execute(delete(VideoAnalytics).where(VideoAnalytics.video_id.in_(vids)))
    else:  # last channel gone: nothing left that this data could belong to
        db.execute(delete(VideoAnalytics))
    db.flush()


# ------------------------------- upload ------------------------------------ #
def _raise_for(r: httpx.Response, what: str) -> None:
    if r.status_code < 400:
        return
    try:
        reason = r.json()["error"]["errors"][0]["reason"]
    except Exception:  # noqa: BLE001
        reason = str(r.status_code)
    if reason in ("quotaExceeded", "uploadLimitExceeded", "dailyLimitExceeded"):
        raise BudgetExceeded(f"YouTube {what}: {reason}")
    if r.status_code >= 500 or r.status_code == 429:
        raise TransientError(f"YouTube {what} returned {r.status_code}")
    raise PermanentError(f"YouTube {what} failed: {reason}")


def upload(db: Session, path: str, *, title: str, description: str, tags: list[str], privacy: str,
           publish_at: datetime | None, synthetic: bool, channel: Channel | None = None) -> str:
    """Resumable upload to the given channel (default: the first connected one). Returns the YouTube video id."""
    _, token = access_token(db, channel)
    size = Path(path).stat().st_size
    status = {"privacyStatus": "private" if publish_at else privacy, "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": synthetic}
    if publish_at:
        status["publishAt"] = publish_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    body = {"snippet": {"title": title[:100], "description": description[:5000], "tags": tags,
                        "categoryId": EDUCATION_CATEGORY, "defaultLanguage": "en", "defaultAudioLanguage": "en"},
            "status": status}
    spend_quota(db, "videos.insert")
    auth = {"Authorization": f"Bearer {token}"}
    with _client() as c:
        r = c.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, json=body,
                   headers={**auth, "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
        _raise_for(r, "upload start")
        session_url = r.headers["Location"]
        sent, failures = 0, 0
        with open(path, "rb") as f:
            while True:
                f.seek(sent)
                chunk = f.read(CHUNK)
                rng = f"bytes {sent}-{sent + len(chunk) - 1}/{size}" if chunk else f"bytes */{size}"
                try:
                    r = c.put(session_url, content=chunk, headers={**auth, "Content-Range": rng})
                except httpx.TransportError:
                    r = None
                if r is None or r.status_code >= 500:
                    failures += 1
                    if failures > 4:
                        raise TransientError("Upload kept failing; it will be retried later")
                    time.sleep(min(30, 2 ** failures))
                    try:  # ask how much the server has before resending
                        q = c.put(session_url, headers={**auth, "Content-Range": f"bytes */{size}"})
                    except httpx.TransportError:
                        continue
                    if q.status_code in (200, 201):
                        return q.json()["id"]
                    if q.status_code == 308:
                        sent = _next_byte(q, 0)
                    continue
                if r.status_code == 308:
                    sent = _next_byte(r, 0)
                    continue
                _raise_for(r, "upload")
                return r.json()["id"]


def _next_byte(r: httpx.Response, default: int) -> int:
    rng = r.headers.get("Range")  # e.g. "bytes=0-8388607"
    return int(rng.rsplit("-", 1)[1]) + 1 if rng else default


# ------------------------------ analytics ---------------------------------- #
ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"


def analytics_report(db: Session, channel: Channel | None = None, **params) -> list[dict]:
    """One YouTube Analytics API query for a connected channel; rows as dicts."""
    _, token = access_token(db, channel)
    with _client() as c:
        r = c.get(ANALYTICS_URL, params={"ids": "channel==MINE", **params}, headers={"Authorization": f"Bearer {token}"})
    _raise_for(r, "analytics")
    data = r.json()
    names = [h["name"] for h in data.get("columnHeaders", [])]
    return [dict(zip(names, row)) for row in data.get("rows", []) or []]
