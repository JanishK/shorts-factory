"""Phase 5: organic marketing drafts (never posted automatically)."""
import subprocess
from datetime import UTC, datetime

import pytest

from app.agents import marketing as mkt_mod
from app.config import get_settings
from app.media.probe import probe
from app.models import SocialPromotion
from app.orchestrator import engine
from app.orchestrator.base import StageContext
from app.sources import reddit
from tests.test_phase2 import FakeLLM
from tests.test_phase3 import MKT_KEYS, MKT_REPLY
from tests.test_phase4 import ready_video

SETTINGS = {"marketing_platforms": ["tiktok", "instagram", "x", "reddit"], "marketing_square_cut": False,
            "schedule_uploads": True, "publishing_times": ["12:00", "17:00"], "publishing_timezone": "UTC"}


def run_marketing(db, video, idea, monkeypatch, reply=MKT_REPLY, **settings):
    monkeypatch.setattr(mkt_mod, "get_client", lambda: FakeLLM({MKT_KEYS: reply}))
    run = engine.create_run(db, "production", video_idea_id=idea.id, start_at="marketing", video_id=video.id)
    db.commit()
    ex = next(e for e in run.executions if e.stage == "marketing")
    logs = []
    res = mkt_mod.MarketingAgent().run(StageContext(db, run, ex, {**SETTINGS, **settings}, lambda l, m: logs.append(m)))
    db.flush()
    return res, logs


def test_drafts_per_platform_with_rules_notes(db, tmp_path, monkeypatch):
    idea, v = ready_video(db, tmp_path)
    res, logs = run_marketing(db, v, idea, monkeypatch)
    promos = {(p.platform, p.community): p for p in db.query(SocialPromotion).all()}
    assert res.output["drafts"] == len(promos) and all(p.status == "draft" for p in promos.values())
    assert promos[("tiktok", None)].caption.startswith("This animal survived open space for 10 days")
    x = promos[("x", None)]
    assert "Like and subscribe" not in x.caption and "{link}" in x.caption   # engagement bait replaced
    assert any("x caption rejected" in m for m in logs)
    subs = {c for (pl, c) in promos if pl == "reddit"}
    assert len(subs) == 4 and {"r/space", "r/biology", "r/NewTubers"} <= subs   # 3 by subject + a creator space
    assert "Rules not checked" in promos[("reddit", "r/biology")].notes
    assert "designated threads" in promos[("reddit", "r/NewTubers")].notes
    assert all(p.suggested_post_at is not None for p in promos.values())


def test_reddit_rules_flag_self_promotion(db, tmp_path, monkeypatch):
    monkeypatch.setattr(reddit, "configured", lambda: True)
    monkeypatch.setattr(reddit, "rules", lambda sub: [{"name": "No self-promotion", "description": "Don't post your own YouTube videos."}]
                        if sub == "biology" else [{"name": "Be civil", "description": "No insults."}])
    idea, v = ready_video(db, tmp_path)
    run_marketing(db, v, idea, monkeypatch, marketing_platforms=["reddit"])
    notes = {p.community: p.notes for p in db.query(SocialPromotion).all()}
    assert "Self-promotion is restricted" in notes["r/biology"] and "Don't post your video" in notes["r/biology"]
    assert "No self-promotion rule found" in notes["r/space"]
    assert db.query(SocialPromotion).filter(SocialPromotion.platform != "reddit").count() == 0


def test_link_and_times_filled_after_upload(db, tmp_path, monkeypatch):
    idea, v = ready_video(db, tmp_path)
    run_marketing(db, v, idea, monkeypatch)
    when = datetime(2026, 12, 2, 17, 0, tzinfo=UTC)
    mkt_mod.schedule_promotions(db, v, when, "https://www.youtube.com/shorts/yt_abc123")
    x = db.query(SocialPromotion).filter(SocialPromotion.platform == "x").one()
    assert "{link}" not in x.caption and "utm_source=x" in x.caption and x.referral_url.startswith("https://www.youtube.com/shorts/yt_abc123?")
    assert x.suggested_post_at == datetime(2026, 12, 2, 17, 30, tzinfo=UTC)


def test_rerun_replaces_drafts_but_keeps_posted(db, tmp_path, monkeypatch, client):
    idea, v = ready_video(db, tmp_path)
    run_marketing(db, v, idea, monkeypatch)
    db.commit()
    tiktok = db.query(SocialPromotion).filter(SocialPromotion.platform == "tiktok").one()
    r = client.patch(f"/api/promotions/{tiktok.id}", json={"status": "posted"})
    assert r.status_code == 200 and r.json()["status"] == "posted"
    assert client.patch(f"/api/promotions/{tiktok.id}", json={"status": "auto-posted"}).status_code == 422
    db.expire_all()
    run_marketing(db, v, idea, monkeypatch)
    assert db.query(SocialPromotion).filter(SocialPromotion.status == "posted").count() == 1
    assert db.query(SocialPromotion).filter(SocialPromotion.platform == "tiktok").count() == 2


def test_square_cut_is_1080_square(tmp_path):
    src = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1080x1920:rate=30:duration=1",
                    "-f", "lavfi", "-i", "sine=duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-shortest", str(src)], check=True)
    out = mkt_mod.square_cut(str(src), tmp_path / "sq.mp4", "ffmpeg")
    info = probe(str(out))
    assert (info["width"], info["height"], info["acodec"]) == (1080, 1080, "aac")
