"""Phase 4: login, token encryption, YouTube OAuth and uploads, SEO, approval gate.

Google is replaced by an httpx MockTransport that follows the documented
request/response shapes; no real account is touched.
"""
import json
import time
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app import security, youtube
from app.agents import publisher as pub_mod
from app.agents import seo as seo_mod
from app.config import get_settings
from app.models import (ApiUsage, AuditLog, Channel, PipelineRun, PublishingRecord, ResearchSource, Script, Video,
                        VideoAnalytics)
from app.orchestrator import engine
from app.orchestrator.base import BudgetExceeded, StageContext
from tests.test_phase2 import GOOD_SCRIPT, FakeLLM, drain, make_idea
from tests.test_phase3 import SEO_KEYS, SEO_REPLY


@pytest.fixture
def cfg(monkeypatch):
    c = get_settings()
    for k, v in {"secret_key": "test-secret", "google_oauth_client_id": "cid.apps.googleusercontent.com",
                 "google_oauth_client_secret": "csecret", "dashboard_url": "http://localhost:8080"}.items():
        monkeypatch.setattr(c, k, v)
    security._failures.clear()
    return c


class FakeGoogle:
    """Token, channels and resumable-upload endpoints."""

    def __init__(self, fail_first_chunk=False):
        self.requests, self.received, self.meta = [], b"", None
        self.fail_first_chunk = fail_first_chunk

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        url = str(req.url)
        if url.startswith(youtube.TOKEN_URL):
            form = parse_qs(req.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                assert form["code"] == ["good-code"] and form["client_secret"] == ["csecret"]
                return httpx.Response(200, json={"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3599})
            return httpx.Response(200, json={"access_token": "at-2", "expires_in": 3599})
        if url.startswith(f"{youtube.API}/channels"):
            return httpx.Response(200, json={"items": [{"id": "UC123", "snippet": {"title": "Tiny Facts"}}]})
        if url.startswith(youtube.REVOKE_URL):
            return httpx.Response(200)
        if url.startswith(youtube.UPLOAD_URL) and req.method == "POST":
            self.meta = json.loads(req.content)
            return httpx.Response(200, headers={"Location": "https://upload.example/session/1"})
        if url.startswith("https://upload.example/session/1"):
            rng = req.headers["Content-Range"]
            if rng.startswith("bytes */"):
                return httpx.Response(308, headers={"Range": f"bytes=0-{len(self.received) - 1}"} if self.received else {})
            if self.fail_first_chunk:
                self.fail_first_chunk = False
                return httpx.Response(503)
            self.received += req.content
            total = int(rng.split("/")[1])
            if len(self.received) >= total:
                return httpx.Response(200, json={"id": "yt_abc123"})
            return httpx.Response(308, headers={"Range": f"bytes=0-{len(self.received) - 1}"})
        return httpx.Response(404)


def use_google(monkeypatch, fake):
    monkeypatch.setattr(youtube, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    monkeypatch.setattr(youtube.time, "sleep", lambda s: None)
    return fake


def connect_channel(db):
    ch = db.query(Channel).first()
    ch.oauth_token_encrypted = security.encrypt({"access_token": "at-1", "refresh_token": "rt-1",
                                                 "expires_at": int(time.time()) + 3000})
    ch.oauth_connected_at = datetime.now(UTC)
    db.commit()
    return ch


def ready_video(db, tmp_path, **kw):
    idea = make_idea(db)
    script = Script(video_idea_id=idea.id, hook=GOOD_SCRIPT["hook"], body=GOOD_SCRIPT["body"], payoff=GOOD_SCRIPT["payoff"],
                    voiceover_text=" ".join(GOOD_SCRIPT[k] for k in ("hook", "body", "payoff")),
                    scene_breakdown=GOOD_SCRIPT["scenes"], word_count=23)
    db.add(script)
    db.flush()
    f = tmp_path / "final.mp4"
    f.write_bytes(b"\x00" * 2500)
    v = Video(video_idea_id=idea.id, script_id=script.id, status="qc_passed", file_path=str(f), qc_score=100,
              chosen_title="The tiny animal that survived open space", titles=["The tiny animal that survived open space"],
              description="d", hashtags=["#Shorts", "#science"], keywords=["tardigrades"], **kw)
    db.add(v)
    db.commit()
    return idea, v


# --------------------------------------------------------------------------- #
# Login and encryption
# --------------------------------------------------------------------------- #
def test_login_required_when_password_set(client, cfg, monkeypatch):
    assert client.get("/api/auth/me").json()["auth_enabled"] is False
    assert client.get("/api/videos").status_code == 200            # no password: open, as before
    monkeypatch.setattr(cfg, "dashboard_password", "correct horse")
    assert client.get("/api/videos").status_code == 401
    assert client.get("/api/health").status_code == 200
    assert client.post("/api/auth/login", json={"password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"password": "correct horse"})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    assert client.get("/api/videos").status_code == 200
    assert client.get("/api/auth/me").json()["logged_in"] is True
    client.cookies.set(security.COOKIE, client.cookies[security.COOKIE][:-2] + "xx")
    assert client.get("/api/videos").status_code == 401             # tampered cookie
    client.post("/api/auth/logout")


def test_login_lockout_after_repeated_failures(client, cfg, monkeypatch):
    monkeypatch.setattr(cfg, "dashboard_password", "pw")
    for _ in range(5):
        assert client.post("/api/auth/login", json={"password": "bad"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": "pw"}).status_code == 429


def test_token_encryption_roundtrip_and_key_change(cfg, monkeypatch):
    blob = security.encrypt({"refresh_token": "rt-secret"})
    assert "rt-secret" not in blob and security.decrypt(blob) == {"refresh_token": "rt-secret"}
    monkeypatch.setattr(cfg, "secret_key", "another")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        security.decrypt(blob)


# --------------------------------------------------------------------------- #
# OAuth connection
# --------------------------------------------------------------------------- #
def test_youtube_connect_flow_stores_encrypted_token(client, db, cfg, monkeypatch):
    use_google(monkeypatch, FakeGoogle())
    assert client.get("/api/integrations/youtube").json()["connected"] is False
    url = client.get("/api/integrations/youtube/connect").json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["access_type"] == ["offline"] and "youtube.upload" in q["scope"][0] and q["client_id"] == ["cid.apps.googleusercontent.com"]
    bad = client.get("/api/integrations/youtube/callback", params={"code": "good-code", "state": "forged"}, follow_redirects=False)
    assert bad.status_code == 303 and "youtube=error" in bad.headers["location"]
    ok = client.get("/api/integrations/youtube/callback", params={"code": "good-code", "state": q["state"][0]},
                    follow_redirects=False)
    assert ok.headers["location"] == "http://localhost:8080/settings?youtube=connected"
    st = client.get("/api/integrations/youtube").json()
    assert st["connected"] and st["channel_name"] == "Tiny Facts" and st["quota_used_today"] == 1
    ch = db.query(Channel).filter(Channel.external_channel_id == "UC123").one()
    assert "rt-1" not in ch.oauth_token_encrypted and security.decrypt(ch.oauth_token_encrypted)["refresh_token"] == "rt-1"
    items = {i["key"]: i for i in client.get("/api/integrations").json()}
    assert items["youtube_oauth"]["status"] == "ready"
    assert "rt-1" not in json.dumps(client.get(f"/api/videos").json())
    v = Video(video_idea_id=make_idea(db).id, status="published")
    db.add(v)
    db.flush()
    db.add(VideoAnalytics(video_id=v.id, snapshot="48h", views=30))
    db.commit()
    client.post("/api/integrations/youtube/disconnect")
    assert client.get("/api/integrations/youtube").json()["connected"] is False
    db.expire_all()
    assert db.query(VideoAnalytics).count() == 0  # API data deleted when access is revoked
    items = {i["key"]: i for i in client.get("/api/integrations").json()}
    assert items["youtube_oauth"]["status"] == "not_connected"


def test_connect_requires_configuration(client):
    r = client.get("/api/integrations/youtube/connect")
    assert r.status_code == 409 and "GOOGLE_OAUTH_CLIENT_ID" in r.json()["detail"]


def test_expired_access_token_is_refreshed(db, cfg, monkeypatch):
    use_google(monkeypatch, FakeGoogle())
    ch = connect_channel(db)
    ch.oauth_token_encrypted = security.encrypt({"access_token": "old", "refresh_token": "rt-1", "expires_at": 0})
    db.commit()
    _, token = youtube.access_token(db)
    assert token == "at-2" and security.decrypt(ch.oauth_token_encrypted)["refresh_token"] == "rt-1"


# --------------------------------------------------------------------------- #
# Upload, quota, scheduling
# --------------------------------------------------------------------------- #
def test_resumable_upload_in_chunks_with_one_server_error(db, tmp_path, cfg, monkeypatch):
    fake = use_google(monkeypatch, FakeGoogle(fail_first_chunk=True))
    monkeypatch.setattr(youtube, "CHUNK", 1000)
    connect_channel(db)
    f = tmp_path / "v.mp4"
    f.write_bytes(bytes(range(256)) * 10)
    when = datetime(2026, 12, 1, 17, 0, tzinfo=UTC)
    vid = youtube.upload(db, str(f), title="T", description="D", tags=["a"], privacy="public", publish_at=when, synthetic=True)
    assert vid == "yt_abc123" and fake.received == f.read_bytes()
    st = fake.meta["status"]
    assert st == {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True,
                  "publishAt": "2026-12-01T17:00:00.000Z"}
    assert fake.meta["snippet"]["categoryId"] == "27"
    assert youtube.quota_used_today(db) == 1600


def test_quota_cap_blocks_upload(db, cfg):
    db.add(ApiUsage(day=datetime.now(UTC).date(), service="youtube", operation="videos.insert", units=9000))
    db.flush()
    with pytest.raises(BudgetExceeded, match="quota"):
        youtube.spend_quota(db, "videos.insert")


def test_next_slot_skips_taken_and_too_soon(db, tmp_path):
    s = {"publishing_times": ["12:00", "17:00"], "publishing_timezone": "UTC"}
    now = datetime(2026, 12, 1, 11, 50, tzinfo=UTC)
    assert pub_mod.next_slot(db, s, now) == datetime(2026, 12, 1, 17, 0, tzinfo=UTC)   # 12:00 is <20 min away
    ready_video(db, tmp_path, scheduled_for=datetime(2026, 12, 1, 17, 0, tzinfo=UTC))
    assert pub_mod.next_slot(db, s, now) == datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    s2 = {**s, "publishing_timezone": "America/New_York"}
    assert pub_mod.next_slot(db, s2, now) == datetime(2026, 12, 1, 22, 0, tzinfo=UTC)  # 17:00 EST


# --------------------------------------------------------------------------- #
# SEO
# --------------------------------------------------------------------------- #
def test_title_rules():
    said = {"10", "2007"}
    assert seo_mod.title_problems("The tiny animal that survived open space", said) == []
    assert seo_mod.title_problems("SHOCKING SPACE animal!!!", said)
    assert "number not in the script" in seo_mod.title_problems("It lasted 30 days in space", said)
    assert seo_mod.title_problems("x" * 80, said)


def test_seo_agent_filters_titles_and_builds_description(db, tmp_path, monkeypatch):
    idea, v = ready_video(db, tmp_path, assets=[{"kind": "voice", "license": "CC BY 4.0",
                                                 "attribution": "Voice model trained on LibriTTS-R (CC BY 4.0)"}])
    from app.models import ResearchRecord
    rec = db.get(ResearchRecord, idea.research_record_id)
    db.add_all([ResearchSource(research_record_id=rec.id, url="https://en.wikipedia.org/wiki/Tardigrade", title="Tardigrade",
                               publisher="en.wikipedia.org", reliability="medium"),
                ResearchSource(research_record_id=rec.id, url="https://www.nasa.gov/t", title="NASA", publisher="nasa.gov",
                               reliability="high")])
    db.commit()
    monkeypatch.setattr(seo_mod, "get_client", lambda: FakeLLM({SEO_KEYS: SEO_REPLY}))
    run = engine.create_run(db, "production", video_idea_id=idea.id, start_at="seo", video_id=v.id)
    db.commit()
    ex = next(e for e in run.executions if e.stage == "seo")
    logs = []
    res = seo_mod.SeoAgent().run(StageContext(db, run, ex, {"synthetic_disclosure": False}, lambda lvl, m: logs.append(m)))
    db.flush()
    assert v.titles[0] == "The tiny animal that survived open space" and len(v.titles) >= 2
    assert not any("SHOCKING" in t or "30" in t for t in v.titles)
    assert v.hashtags[0] == "#Shorts" and "#science" in v.hashtags and "#tardigrades" in v.hashtags
    d = v.description
    assert d.index("NASA") < d.index("Tardigrade:")            # high-reliability source first
    assert "Credits: Voice model trained on LibriTTS-R (CC BY 4.0)" in d and "computer-generated" in d
    assert res.output["source"] == "model" and sum("rejected" in m for m in logs) == 2


def test_metadata_edit_rejects_clickbait(client, db, tmp_path):
    _, v = ready_video(db, tmp_path)
    r = client.put(f"/api/videos/{v.id}/metadata", json={"chosen_title": "YOU WON'T BELIEVE THIS", "description": "x"})
    assert r.status_code == 422
    r = client.put(f"/api/videos/{v.id}/metadata", json={"chosen_title": "Space could not stop this animal",
                                                         "description": "New text", "hashtags": ["Shorts", "#bio!"]})
    assert r.status_code == 200 and r.json()["chosen_title"] == "Space could not stop this animal"
    assert r.json()["hashtags"] == ["#Shorts", "#bio"]


# --------------------------------------------------------------------------- #
# Approval gate and publishing
# --------------------------------------------------------------------------- #
def test_publish_needs_approval_then_uploads_once(client, db, tmp_path, cfg, monkeypatch):
    fake = use_google(monkeypatch, FakeGoogle())
    connect_channel(db)
    idea, v = ready_video(db, tmp_path)
    from app.orchestrator import registry
    run = engine.create_run(db, "production", video_idea_id=idea.id, start_at="publishing", video_id=v.id)
    db.commit()
    drain(db, registry.REGISTRY)
    db.refresh(run)
    db.refresh(v)
    assert run.status == "awaiting_approval" and v.status == "awaiting_approval" and fake.meta is None
    assert client.post(f"/api/videos/{v.id}/decision", json={"decision": "approved"}).status_code == 200
    db.expire_all()
    drain(db, registry.REGISTRY)
    run = db.get(PipelineRun, run.id)
    v = db.get(Video, v.id)
    assert run.status == "succeeded", [(e.stage, e.status, e.error) for e in run.executions]
    rec = db.query(PublishingRecord).one()
    assert rec.external_id == "yt_abc123" and rec.url.endswith("/shorts/yt_abc123") and rec.visibility == "private"
    assert v.status == "scheduled" and v.scheduled_for == rec.scheduled_for
    assert fake.meta["snippet"]["title"] == "The tiny animal that survived open space"
    assert "tardigrades" in fake.meta["snippet"]["tags"] and "science" in fake.meta["snippet"]["tags"]
    assert db.query(AuditLog).filter(AuditLog.action == "video.approved").count() == 1
    # A retry of the stage never uploads twice.
    ex = next(e for e in run.executions if e.stage == "publishing")
    out = pub_mod.Publisher().run(StageContext(db, run, ex, {}, lambda *a: None))
    assert out.output["youtube_id"] == "yt_abc123" and db.query(PublishingRecord).count() == 1


def test_publishing_blocks_until_youtube_connected(db, tmp_path, cfg, monkeypatch):
    idea, v = ready_video(db, tmp_path)
    from app.orchestrator import registry
    run = engine.create_run(db, "production", video_idea_id=idea.id, start_at="publishing", video_id=v.id)
    engine.approve_publishing(db, run.id, "test")
    db.commit()
    drain(db, registry.REGISTRY)
    db.refresh(run)
    ex = next(e for e in run.executions if e.stage == "publishing")
    assert ex.status == "not_connected" and "YouTube OAuth" in ex.error


def test_target_length_adapts_to_retention(monkeypatch):
    from types import SimpleNamespace
    from app import learning
    s = {"experiment_min_samples": 3, "video_duration_seconds": 60}
    vids = lambda pct, start=1: [(SimpleNamespace(id=i), None, pct) for i in range(start, start + 3)]
    monkeypatch.setattr(learning, "performance", lambda db: vids(40))
    prefs = {}
    assert learning.adapt_length(None, s, prefs)["to_s"] == 50
    assert prefs["length_changed_after_video_id"] == 3
    assert learning.adapt_length(None, s, prefs) is None  # waits for new videos
    monkeypatch.setattr(learning, "performance", lambda db: vids(90, 4))
    assert learning.adapt_length(None, {**s, "video_duration_seconds": 50}, prefs)["to_s"] == 55
