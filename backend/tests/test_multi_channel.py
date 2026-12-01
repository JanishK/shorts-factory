"""Several YouTube channels: adding, per-channel slots and caps, batch publishing."""
from __future__ import annotations

import time
from datetime import UTC, datetime
from urllib.parse import parse_qs

import httpx

from app import security, youtube
from app.agents import publisher as pub_mod
from app.models import Channel, PipelineRun, PublishingRecord, TrendingTopic, User, Video
from app.orchestrator import engine, registry
from tests.test_phase2 import drain
from tests.test_phase4 import FakeGoogle, cfg, ready_video, use_google  # noqa: F401


class TwoChannelGoogle(FakeGoogle):
    """The authorization code decides which channel the account owns."""

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.startswith(youtube.TOKEN_URL):
            form = parse_qs(req.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                self.last_code = form["code"][0]
                return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt", "expires_in": 3599})
        if url.startswith(f"{youtube.API}/channels"):
            n = getattr(self, "last_code", "A")
            return httpx.Response(200, json={"items": [{"id": f"UC{n}", "snippet": {"title": f"Channel {n}"}}]})
        return super().__call__(req)


def add_channel(db, name):
    u = db.query(User).first()
    ch = Channel(user_id=u.id, name=name, platform="youtube", external_channel_id=f"UC{name}",
                 oauth_token_encrypted=security.encrypt({"access_token": "at", "refresh_token": "rt",
                                                         "expires_at": int(time.time()) + 3000}),
                 oauth_connected_at=datetime.now(UTC))
    db.add(ch)
    db.commit()
    return ch


def test_connecting_a_second_account_adds_a_channel(client, db, cfg, monkeypatch):  # noqa: F811
    use_google(monkeypatch, TwoChannelGoogle())
    for code in ("A", "B", "A"):  # A again = reconnect, not a duplicate
        state = parse_qs(client.get("/api/integrations/youtube/connect").json()["url"].split("?", 1)[1])["state"][0]
        client.get("/api/integrations/youtube/callback", params={"code": code, "state": state}, follow_redirects=False)
    st = client.get("/api/integrations/youtube").json()
    assert sorted(c["name"] for c in st["channels"]) == ["Channel A", "Channel B"]
    assert st["uploads_left_today"] == 6
    # Disconnect one; the other keeps working.
    bid = next(c["id"] for c in st["channels"] if c["name"] == "Channel B")
    st = client.post("/api/integrations/youtube/disconnect", params={"channel_id": bid}).json()
    assert [c["name"] for c in st["channels"]] == ["Channel A"]


def test_channel_settings_and_validation(client, db, cfg):
    ch = add_channel(db, "A")
    r = client.patch(f"/api/channels/{ch.id}", json={"niche": "space", "daily_upload_cap": 2, "publish_times": ["09:00", "18:30"]})
    assert r.status_code == 200 and r.json()["daily_upload_cap"] == 2 and r.json()["publish_times"] == ["09:00", "18:30"]
    assert client.patch(f"/api/channels/{ch.id}", json={"publish_times": ["25:00"]}).status_code == 422
    r = client.patch(f"/api/channels/{ch.id}", json={"clear_cap": True, "clear_times": True})
    assert r.json()["daily_upload_cap"] is None and r.json()["publish_times"] is None


def test_slots_are_per_channel_and_cap_is_per_day(db, tmp_path, cfg):
    a, b = add_channel(db, "A"), add_channel(db, "B")
    s = {"publishing_times": ["12:00", "17:00"], "publishing_timezone": "UTC"}
    now = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)
    ready_video(db, tmp_path, scheduled_for=datetime(2026, 12, 1, 12, 0, tzinfo=UTC), channel_id=a.id)
    assert pub_mod.next_slot(db, s, now, a) == datetime(2026, 12, 1, 17, 0, tzinfo=UTC)
    assert pub_mod.next_slot(db, s, now, b) == datetime(2026, 12, 1, 12, 0, tzinfo=UTC)   # B's 12:00 is free
    a.daily_upload_cap = 1
    assert pub_mod.next_slot(db, s, now, a) == datetime(2026, 12, 2, 12, 0, tzinfo=UTC)   # cap reached today
    b.publish_times = ["08:00"]
    assert pub_mod.next_slot(db, s, now, b) == datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


def test_batch_publish_spreads_videos_and_uploads_each_once(client, db, tmp_path, cfg, monkeypatch):  # noqa: F811
    fake = use_google(monkeypatch, FakeGoogle())
    a, b = add_channel(db, "A"), add_channel(db, "B")
    vids = []
    for i in range(4):
        db.query(TrendingTopic).filter(TrendingTopic.dedupe_key == "tardi").update({"dedupe_key": f"old{i}"})  # make_idea always inserts the same topic
        idea, v = ready_video(db, tmp_path)
        engine.create_run(db, "production", video_idea_id=idea.id, start_at="publishing", video_id=v.id)
        vids.append(v.id)
    db.commit()
    drain(db, registry.REGISTRY)  # all four now wait for approval
    r = client.post("/api/videos/publish-batch", json={}).json()
    assert len(r["approved"]) == 4 and r["skipped"] == []
    assert sorted(x["channel"] for x in r["approved"]) == ["A", "A", "B", "B"]
    db.expire_all()
    drain(db, registry.REGISTRY)
    recs = db.query(PublishingRecord).all()
    assert len(recs) == 4 and {x.channel_id for x in recs} == {a.id, b.id}
    assert len({(x.channel_id, x.scheduled_for) for x in recs}) == 4          # no two videos in one channel slot
    assert all(db.get(Video, i).channel_id for i in vids)
    assert db.query(PipelineRun).filter(PipelineRun.status == "succeeded").count() == 4
    assert client.post("/api/videos/publish-batch", json={}).json()["approved"] == []   # nothing left


def test_batch_needs_a_connected_channel_and_respects_channel_filter(client, db, tmp_path, cfg):
    assert client.post("/api/videos/publish-batch", json={}).status_code == 409
    a, b = add_channel(db, "A"), add_channel(db, "B")
    idea, v = ready_video(db, tmp_path)
    engine.create_run(db, "production", video_idea_id=idea.id, start_at="publishing", video_id=v.id)
    db.commit()
    drain(db, registry.REGISTRY)
    r = client.post("/api/videos/publish-batch", json={"channel_ids": [b.id]}).json()
    assert [x["channel"] for x in r["approved"]] == ["B"]


def test_paused_channel_gets_nothing(db, tmp_path, cfg):
    a, b = add_channel(db, "A"), add_channel(db, "B")
    b.enabled = False
    db.commit()
    _, v = ready_video(db, tmp_path)
    assert pub_mod.pick_channel(db, v, {"schedule_uploads": True, "publishing_times": ["12:00"],
                                        "publishing_timezone": "UTC"}).id == a.id
