"""TikTok Content Posting API: OAuth connection and video posting.

Official endpoints only, with the operator's own TikTok developer app. Tokens are stored encrypted on a
Channel row with platform "tiktok" and never returned by the API. Until TikTok audits the app every direct
post is forced private (SELF_ONLY); "inbox" mode sends the video to the creator's TikTok drafts instead.
"""
from __future__ import annotations

import time
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import security
from app.config import get_settings
from app.models import Channel, PublishingRecord, User, Video
from app.orchestrator.base import BudgetExceeded, PermanentError, TransientError

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
TOKEN_URL = f"{API}/oauth/token/"
REVOKE_URL = f"{API}/oauth/revoke/"
SCOPES = "video.publish,video.upload"
MIN_CHUNK, MAX_CHUNK = 5 * 1024 * 1024, 64 * 1024 * 1024
HASHTAG_LIMIT = 5


def _client() -> httpx.Client:
    return httpx.Client(timeout=120)


def caption(title: str, hashtags: list[str]) -> str:
    """Short caption for TikTok: the title and a few hashtags (#fyp first; #shorts is a YouTube thing)."""
    tags = ["#fyp"]
    for h in hashtags:
        h = "#" + h.strip().lstrip("#").replace(" ", "")
        if len(h) > 1 and h.lower() not in ("#shorts", "#fyp") and h.lower() not in [t.lower() for t in tags]:
            tags.append(h)
    return f"{title.strip()[:120]} {' '.join(tags[:HASHTAG_LIMIT])}"[:2200]


# ------------------------------- OAuth ------------------------------------- #
def auth_url(state: str) -> str:
    cfg = get_settings()
    q = {"client_key": cfg.tiktok_client_key, "scope": SCOPES, "response_type": "code",
         "redirect_uri": cfg.tiktok_redirect_uri, "state": state}
    return f"{AUTH_URL}?{urllib.parse.urlencode(q)}"


def _token_request(data: dict) -> dict:
    cfg = get_settings()
    with _client() as c:
        r = c.post(TOKEN_URL, data={"client_key": cfg.tiktok_client_key, "client_secret": cfg.tiktok_client_secret, **data},
                   headers={"Content-Type": "application/x-www-form-urlencoded"})
    if r.status_code >= 500:
        raise TransientError(f"TikTok token endpoint returned {r.status_code}")
    body = r.json() if r.content else {}
    if r.status_code != 200 or "access_token" not in body:
        raise PermanentError(f"TikTok refused the token request: {body.get('error_description') or body.get('error') or r.status_code}")
    body["expires_at"] = int(time.time()) + int(body.get("expires_in", 86400)) - 60
    return body


def _store(ch: Channel, tok: dict) -> None:
    ch.oauth_token_encrypted = security.encrypt({k: tok[k] for k in ("access_token", "refresh_token", "expires_at")})


def connect(db: Session, code: str) -> Channel:
    """Exchange the authorisation code and store the token encrypted on a TikTok channel row."""
    cfg = get_settings()
    tok = _token_request({"code": code, "grant_type": "authorization_code", "redirect_uri": cfg.tiktok_redirect_uri})
    if not tok.get("refresh_token"):
        raise PermanentError("TikTok did not return a refresh token; connect again")
    open_id = tok.get("open_id") or ""
    ch = db.scalar(select(Channel).where(Channel.platform == "tiktok", Channel.external_channel_id == open_id))
    if ch is None:
        user = db.scalar(select(User).order_by(User.id).limit(1))
        ch = Channel(user_id=user.id, name="TikTok", platform="tiktok", external_channel_id=open_id)
        db.add(ch)
    _store(ch, tok)
    ch.oauth_connected_at = datetime.now(UTC)
    try:  # the account name is nice to have; connecting works without it
        info = creator_info(tok["access_token"])
        ch.name = "TikTok @" + (info.get("creator_username") or info.get("creator_nickname") or open_id[:6])
    except Exception:  # noqa: BLE001
        pass
    db.flush()
    return ch


def connected_channels(db: Session, *, only_enabled: bool = False) -> list[Channel]:
    q = select(Channel).where(Channel.platform == "tiktok", Channel.oauth_token_encrypted.is_not(None))
    if only_enabled:
        q = q.where(Channel.enabled.is_(True))
    return list(db.scalars(q.order_by(Channel.id)))


def connected_channel(db: Session, channel_id: int | None = None) -> Channel | None:
    chans = connected_channels(db)
    if channel_id is not None:
        return next((c for c in chans if c.id == channel_id), None)
    return chans[0] if chans else None


def access_token(db: Session, ch: Channel) -> str:
    tok = security.decrypt(ch.oauth_token_encrypted)
    if tok["expires_at"] <= time.time():
        fresh = _token_request({"refresh_token": tok["refresh_token"], "grant_type": "refresh_token"})
        # TikTok may hand back a different refresh token; the new one replaces the old.
        _store(ch, {"access_token": fresh["access_token"], "expires_at": fresh["expires_at"],
                    "refresh_token": fresh.get("refresh_token") or tok["refresh_token"]})
        db.flush()
        return fresh["access_token"]
    return tok["access_token"]


def disconnect(db: Session, channel_id: int | None = None) -> None:
    ch = connected_channel(db, channel_id)
    if ch is None:
        return
    try:
        tok = security.decrypt(ch.oauth_token_encrypted)
        cfg = get_settings()
        with _client() as c:
            c.post(REVOKE_URL, data={"client_key": cfg.tiktok_client_key, "client_secret": cfg.tiktok_client_secret,
                                     "token": tok["access_token"]})
    except Exception:  # noqa: BLE001 - clearing locally matters more than the revoke call
        pass
    ch.oauth_token_encrypted, ch.oauth_connected_at = None, None
    db.flush()


# ------------------------------- posting ----------------------------------- #
def _raise_for(r: httpx.Response, what: str) -> dict:
    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        body = {}
    code = (body.get("error") or {}).get("code") or ""
    if r.status_code < 400 and code in ("", "ok"):
        return body
    if r.status_code >= 500 or r.status_code == 429 or code == "rate_limit_exceeded":
        raise TransientError(f"TikTok {what} returned {r.status_code}")
    if code in ("spam_risk_too_many_posts", "reached_active_user_cap", "spam_risk_too_many_pending_share"):
        raise BudgetExceeded(f"TikTok {what}: {code}")
    raise PermanentError(f"TikTok {what} failed: {code or r.status_code} {(body.get('error') or {}).get('message', '')}".strip())


def creator_info(token: str) -> dict:
    with _client() as c:
        r = c.post(f"{API}/post/publish/creator_info/query/", headers={"Authorization": f"Bearer {token}"})
    return _raise_for(r, "creator info").get("data", {})


def _chunks(size: int) -> tuple[int, int]:
    """(chunk_size, total_chunk_count): under 5 MB goes as one piece; the last chunk absorbs the remainder."""
    if size <= MAX_CHUNK:
        return size, 1
    chunk = MAX_CHUNK
    return chunk, size // chunk


def post_video(db: Session, ch: Channel, path: str, *, caption_text: str, mode: str, privacy: str,
               ai_generated: bool = True) -> tuple[str, str]:
    """Send a video to TikTok. Returns (publish_id, privacy actually used). mode: direct | inbox."""
    token = access_token(db, ch)
    auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}
    size = Path(path).stat().st_size
    chunk, count = _chunks(size)
    source = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}
    used = privacy
    with _client() as c:
        if mode == "inbox":
            r = c.post(f"{API}/post/publish/inbox/video/init/", headers=auth, json={"source_info": source})
            body = _raise_for(r, "draft upload")
            used = "INBOX"
        else:
            info = creator_info(token)
            options = info.get("privacy_level_options") or []
            if options and used not in options:
                used = "SELF_ONLY" if "SELF_ONLY" in options else options[-1]
            payload = lambda priv: {"post_info": {"title": caption_text, "privacy_level": priv, "is_aigc": ai_generated},  # noqa: E731
                                    "source_info": source}
            r = c.post(f"{API}/post/publish/video/init/", headers=auth, json=payload(used))
            if r.status_code == 403 and used != "SELF_ONLY" and "unaudited_client" in r.text:
                used = "SELF_ONLY"  # the app has not passed TikTok's audit yet: private is all it may do
                r = c.post(f"{API}/post/publish/video/init/", headers=auth, json=payload(used))
            body = _raise_for(r, "post")
        data = body.get("data", {})
        publish_id, upload_url = data.get("publish_id"), data.get("upload_url")
        if not publish_id or not upload_url:
            raise PermanentError("TikTok did not return an upload address")
        with open(path, "rb") as f:
            sent = 0
            for i in range(count):
                n = size - sent if i == count - 1 else chunk
                buf = f.read(n)
                rng = f"bytes {sent}-{sent + len(buf) - 1}/{size}"
                for attempt in range(4):
                    try:
                        u = c.put(upload_url, content=buf, headers={"Content-Type": "video/mp4", "Content-Range": rng,
                                                                    "Content-Length": str(len(buf))})
                    except httpx.TransportError:
                        u = None
                    if u is not None and u.status_code in (201, 206):
                        break
                    if u is not None and u.status_code < 500:
                        raise PermanentError(f"TikTok chunk upload failed: {u.status_code}")
                    time.sleep(min(20, 2 ** attempt))
                else:
                    raise TransientError("TikTok upload kept failing; it will be retried later")
                sent += len(buf)
    return publish_id, used


def fetch_status(db: Session, ch: Channel, publish_id: str) -> dict:
    token = access_token(db, ch)
    with _client() as c:
        r = c.post(f"{API}/post/publish/status/fetch/", headers={"Authorization": f"Bearer {token}"},
                   json={"publish_id": publish_id})
    return _raise_for(r, "status").get("data", {})


# ------------------------------- queue ------------------------------------- #

def queue(db: Session, video: Video, when: datetime | None) -> int:
    """Line the video up for every connected, enabled TikTok account at the same time as its YouTube slot."""
    n = 0
    for ch in connected_channels(db, only_enabled=True):
        if db.scalar(select(PublishingRecord.id).where(PublishingRecord.video_id == video.id,
                                                       PublishingRecord.channel_id == ch.id)):
            continue
        db.add(PublishingRecord(video_id=video.id, channel_id=ch.id, platform="tiktok", status="pending",
                                scheduled_for=when or datetime.now(UTC), visibility="private"))
        db.flush()
        n += 1
    return n


def post_due(db: Session, settings: dict, now: datetime | None = None) -> list[int]:
    """Post every queued TikTok whose time has come, and check on the ones sent. Failures never touch YouTube."""
    now = now or datetime.now(UTC)
    done: list[int] = []
    recs = db.scalars(select(PublishingRecord).where(
        PublishingRecord.platform == "tiktok", PublishingRecord.status == "pending",
        PublishingRecord.scheduled_for <= now).order_by(PublishingRecord.scheduled_for).limit(3)).all()
    for rec in recs:
        ch, video = db.get(Channel, rec.channel_id), db.get(Video, rec.video_id)
        try:
            if ch is None or not ch.oauth_token_encrypted or not ch.enabled:
                raise PermanentError("TikTok is not connected")
            if video is None or not video.file_path or video.status == "rejected":
                raise PermanentError("The video is not available")
            pid, used = post_video(db, ch, video.file_path, caption_text=caption(video.chosen_title or "", list(video.hashtags or [])),
                                   mode=settings["tiktok_post_mode"], privacy=settings["tiktok_privacy"],
                                   ai_generated=True)
            rec.status, rec.external_id, rec.error = "uploaded", pid, None
            rec.visibility = "draft" if used == "INBOX" else ("public" if used == "PUBLIC_TO_EVERYONE" else "private")
            rec.published_at = now if rec.visibility == "public" else None
            done.append(rec.id)
        except TransientError as e:
            rec.error = str(e)[:300]
            if now - rec.scheduled_for > timedelta(hours=12):
                rec.status = "failed"
        except (PermanentError, BudgetExceeded, OSError) as e:
            rec.error = str(e)[:300]
            # Daily caps lift tomorrow, so those wait; anything else will not fix itself.
            if not isinstance(e, BudgetExceeded) or now - rec.scheduled_for > timedelta(hours=30):
                rec.status = "failed"
        db.commit()
    return done
