"""TikTok publishing: queueing, direct and inbox posting, token refresh, failure isolation."""
from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app import security, settings_service, tiktok
from app.models import Channel, PublishingRecord, User
from tests.test_phase4 import cfg, ready_video  # noqa: F401


class FakeTikTok:
    def __init__(self, options=("SELF_ONLY",), unaudited=False):
        self.calls, self.options, self.unaudited, self.puts = [], list(options), unaudited, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        self.calls.append(url)
        ok = {"error": {"code": "ok", "message": ""}}
        if url.endswith("/oauth/token/"):
            return httpx.Response(200, json={"access_token": "new", "refresh_token": "rt2", "expires_in": 86400, "open_id": "oid"})
        if url.endswith("/creator_info/query/"):
            return httpx.Response(200, json={**ok, "data": {"creator_username": "me", "privacy_level_options": self.options}})
        if url.endswith("/video/init/"):
            body = json.loads(req.content)
            if self.unaudited and body["post_info"]["privacy_level"] != "SELF_ONLY":
                return httpx.Response(403, json={"error": {"code": "unaudited_client_can_only_post_to_private_accounts", "message": ""}})
            self.last_init = body
            return httpx.Response(200, json={**ok, "data": {"publish_id": "p1", "upload_url": "https://up.example/u"}})
        if url == "https://up.example/u":
            self.puts.append(req.headers["Content-Range"])
            return httpx.Response(201)
        return httpx.Response(404)


@pytest.fixture
def fake(monkeypatch, cfg):
    f = FakeTikTok()
    monkeypatch.setattr(tiktok, "_client", lambda: httpx.Client(transport=httpx.MockTransport(f)))
    monkeypatch.setattr(cfg, "tiktok_client_key", "ck")
    monkeypatch.setattr(cfg, "tiktok_client_secret", "cs")
    return f


def add_tt(db):
    u = db.query(User).first()
    ch = Channel(user_id=u.id, name="TikTok @me", platform="tiktok", external_channel_id="oid",
                 oauth_token_encrypted=security.encrypt({"access_token": "at", "refresh_token": "rt",
                                                         "expires_at": int(time.time()) + 3000}),
                 oauth_connected_at=datetime.now(UTC))
    db.add(ch)
    db.flush()
    return ch


def test_caption_is_short_with_fyp_and_no_shorts_tag():
    c = tiktok.caption("Why the sky is blue", ["#Shorts", "science", "#Space Facts", "a", "b", "c", "d"])
    assert c.startswith("Why the sky is blue #fyp #science #SpaceFacts")
    assert "#shorts" not in c.lower() and len(c.split("#")) - 1 <= 5


def test_direct_post_forces_private_when_unaudited(db, fake, tmp_path):
    fake.options, fake.unaudited = ["PUBLIC_TO_EVERYONE", "SELF_ONLY"], True
    ch = add_tt(db)
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 1000)
    pid, used = tiktok.post_video(db, ch, str(f), caption_text="hi #fyp", mode="direct", privacy="PUBLIC_TO_EVERYONE")
    assert (pid, used) == ("p1", "SELF_ONLY")
    assert fake.last_init["post_info"]["is_aigc"] is True and fake.puts == ["bytes 0-999/1000"]


def test_inbox_mode_sends_to_drafts(db, fake, tmp_path):
    ch = add_tt(db)
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 10)
    _, used = tiktok.post_video(db, ch, str(f), caption_text="x", mode="inbox", privacy="SELF_ONLY")
    assert used == "INBOX" and any(c.endswith("/inbox/video/init/") for c in fake.calls)


def test_expired_token_refreshes_and_keeps_new_refresh_token(db, fake):
    ch = add_tt(db)
    ch.oauth_token_encrypted = security.encrypt({"access_token": "old", "refresh_token": "rt", "expires_at": 1})
    assert tiktok.access_token(db, ch) == "new"
    assert security.decrypt(ch.oauth_token_encrypted)["refresh_token"] == "rt2"


def test_queue_and_post_due(db, fake, tmp_path):
    ch = add_tt(db)
    video = ready_video(db, tmp_path)[1]
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x" * 10)
    video.file_path = str(f)
    assert tiktok.queue(db, video, datetime.now(UTC) + timedelta(hours=2)) == 1
    assert tiktok.queue(db, video, None) == 0  # once per account
    s = settings_service.get_all(db)
    assert tiktok.post_due(db, s) == []  # not due yet
    rec = db.query(PublishingRecord).filter_by(platform="tiktok").one()
    rec.scheduled_for = datetime.now(UTC) - timedelta(minutes=1)
    db.flush()
    assert tiktok.post_due(db, s) == [rec.id]
    db.refresh(rec)
    assert rec.status == "uploaded" and rec.external_id == "p1" and rec.visibility == "private"


def test_permanent_failure_is_recorded_not_raised(db, fake, tmp_path):
    ch = add_tt(db)
    video = ready_video(db, tmp_path)[1]
    video.file_path = str(tmp_path / "missing.mp4")
    tiktok.queue(db, video, None)
    db.flush()
    rec = db.query(PublishingRecord).filter_by(platform="tiktok").one()
    rec.scheduled_for = datetime.now(UTC) - timedelta(minutes=1)
    assert tiktok.post_due(db, settings_service.get_all(db)) == []  # recorded, not raised
    db.refresh(rec)
    assert rec.status == "failed" and rec.error


def test_connect_endpoint_flow(client, db, fake, monkeypatch):
    from app.api import auth as auth_api
    r = client.get("/api/integrations/tiktok/connect")
    assert r.status_code == 200 and "client_key=ck" in r.json()["url"] and "video.publish" in r.json()["url"]
    state = security.sign({"purpose": "tiktok", "nonce": "n", "exp": int(time.time()) + 60})
    r = client.get(f"/api/integrations/tiktok/callback?code=abc&state={state}", follow_redirects=False)
    assert r.status_code == 303 and "tiktok=connected" in r.headers["location"]
    st = client.get("/api/integrations/tiktok").json()
    assert st["connected"] and st["channels"][0]["name"] == "TikTok @me"
    assert "access_token" not in json.dumps(st)
    assert auth_api  # module imported
