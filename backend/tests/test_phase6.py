"""Phase 6: Analytics agent, experiments, learning loop, adaptive scheduler.

The YouTube Analytics API is replaced by an httpx MockTransport returning
the documented report shape (columnHeaders + rows).
"""
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app import learning, settings_service, youtube
from app.agents.analytics import AnalyticsAgent
from app.agents.improvement import ImprovementAgent
from app.models import Experiment, PipelineRun, PublishingRecord, Video, VideoAnalytics
from app.orchestrator import engine, scheduler
from app.orchestrator.base import StageContext
from tests.test_phase2 import make_idea
from tests.test_phase4 import cfg, connect_channel, ready_video  # noqa: F401  (cfg is a fixture)


class FakeAnalytics:
    def __init__(self):
        self.queries = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.startswith(youtube.TOKEN_URL):
            return httpx.Response(200, json={"access_token": "at-2", "expires_in": 3599})
        assert url.startswith(youtube.ANALYTICS_URL)
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        self.queries.append(q)
        assert q["ids"] == "channel==MINE" and q["filters"].startswith("video==")
        dims = q.get("dimensions")
        metrics = q["metrics"].split(",")
        if dims == "elapsedVideoTimeRatio":
            return self._report(["elapsedVideoTimeRatio", "audienceWatchRatio"], [[0.5, 0.9], [1.0, 0.7]])
        if dims == "insightTrafficSourceType":
            return self._report(["insightTrafficSourceType", "views"], [["SHORTS", 900], ["YT_SEARCH", 40]])
        base = [120, 6.4, 81.5, 9, 2, 3, 1]
        if dims == "day":
            start, end = date.fromisoformat(q["startDate"]), date.fromisoformat(q["endDate"])
            rows = [[(start + timedelta(days=i)).isoformat(), *base] for i in range((end - start).days + 1)]
            return self._report(["day", *metrics], rows)
        return self._report(metrics, [base])

    @staticmethod
    def _report(names, rows):
        return httpx.Response(200, json={"columnHeaders": [{"name": n} for n in names], "rows": rows})


def ctx_for(db, kind="analytics", stage="analytics", **settings):
    run = engine.create_run(db, kind)
    db.commit()
    ex = next(e for e in run.executions if e.stage == stage)
    logs = []
    return StageContext(db, run, ex, {**settings_service.get_all(db), **settings}, lambda lvl, m: logs.append(m)), logs


def uploaded(db, tmp_path, days_ago, ext="yt_1"):
    idea, v = ready_video(db, tmp_path)
    rec = PublishingRecord(video_id=v.id, status="uploaded", external_id=ext,
                           published_at=datetime.now(UTC) - timedelta(days=days_ago))
    db.add(rec)
    db.commit()
    return v, rec


# --------------------------------------------------------------------------- #
# Analytics agent
# --------------------------------------------------------------------------- #
def test_analytics_captures_only_final_milestones(db, tmp_path, cfg, monkeypatch):  # noqa: F811
    connect_channel(db)
    fake = FakeAnalytics()
    monkeypatch.setattr(youtube, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    v, _ = uploaded(db, tmp_path, days_ago=5)
    ctx, _ = ctx_for(db)
    out = AnalyticsAgent().run(ctx).output
    snaps = {a.snapshot for a in db.query(VideoAnalytics).filter_by(video_id=v.id)}
    # 5 days ago with a 2-day lag: day 1 and days 1-2 are final, 7d is not yet.
    assert {"24h", "48h", "daily"} <= snaps and "7d" not in snaps
    daily = db.query(VideoAnalytics).filter_by(video_id=v.id, snapshot="daily").all()
    assert len(daily) == 3 and all(d.day for d in daily)
    m = db.query(VideoAnalytics).filter_by(video_id=v.id, snapshot="24h").one()
    assert m.views == 120 and m.avg_pct_viewed == 81.5 and m.subscribers_gained == 1
    assert out["api_calls"] == 3

    # Running again is idempotent: nothing new is final, so no API calls.
    ctx, _ = ctx_for(db)
    assert AnalyticsAgent().run(ctx).output["api_calls"] == 0


def test_analytics_7d_has_retention_and_sources(db, tmp_path, cfg, monkeypatch):  # noqa: F811
    connect_channel(db)
    fake = FakeAnalytics()
    monkeypatch.setattr(youtube, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    v, _ = uploaded(db, tmp_path, days_ago=12)
    ctx, _ = ctx_for(db)
    AnalyticsAgent().run(ctx)
    a = db.query(VideoAnalytics).filter_by(video_id=v.id, snapshot="7d").one()
    assert a.retention_curve == [[0.5, 0.9], [1.0, 0.7]]
    assert a.traffic_sources == {"SHORTS": 900, "YT_SEARCH": 40}
    assert db.query(VideoAnalytics).filter_by(video_id=v.id, snapshot="daily").count() == 10


def test_analytics_endpoint_uses_days_and_milestones(client, db, tmp_path):
    _, v = ready_video(db, tmp_path)
    for d in (2, 1):
        db.add(VideoAnalytics(video_id=v.id, snapshot="daily", day=date(2026, 11, d), views=10 * d))
    db.add(VideoAnalytics(video_id=v.id, snapshot="48h", day=date(2026, 11, 2), views=30, avg_pct_viewed=70))
    db.commit()
    r = client.get("/api/analytics").json()
    assert [t["date"] for t in r["timeseries"]] == ["2026-11-01", "2026-11-02"]
    assert r["top_videos"][0]["views"] == 30 and r["top_videos"][0]["snapshot"] == "48h"


# --------------------------------------------------------------------------- #
# Experiments and statistics
# --------------------------------------------------------------------------- #
def test_compare_needs_samples_and_a_real_gap():
    assert learning.compare({"a": [80, 82], "b": [60]}, 3)["ready"] is False
    close = learning.compare({"a": [70, 72, 68, 71], "b": [69, 71, 70, 67]}, 3)
    assert close["ready"] and close["winner"] is None
    clear = learning.compare({"a": [85, 88, 86, 87], "b": [60, 62, 61, 63]}, 3)
    assert clear["winner"] == "a" and clear["gap"] > 2 * clear["se"]


def test_assign_rotates_variants_evenly(db):
    learning.ensure_experiments(db, 3)
    idea = make_idea(db)
    seen = []
    for _ in range(6):
        style = learning.assign(db, "animation_style")
        seen.append(style)
        db.add(Video(video_idea_id=idea.id, animation_style=style))
        db.flush()
    assert sorted(seen) == sorted(list(learning.STYLES) * 2)
    assert learning.assign(db, "hook_length") is None  # observed, not assigned


def add_result(db, idea, style, pct, category_topic=None):
    v = Video(video_idea_id=idea.id, animation_style=style, voice_personality="curious_explainer")
    db.add(v)
    db.flush()
    db.add(VideoAnalytics(video_id=v.id, snapshot="7d", day=date.today(), views=100, avg_pct_viewed=pct))
    return v


def test_improvement_concludes_and_applies_only_when_allowed(db):
    learning.ensure_experiments(db, 3)
    db.flush()
    idea = make_idea(db)
    for style, pcts in {"motion_graphics_2d": [88, 90, 89], "educational_3d": [60, 61, 62], "cinematic": [55, 57, 56]}.items():
        for p in pcts:
            add_result(db, idea, style, p)
    db.commit()
    ctx, logs = ctx_for(db, "analytics", "improvement", experiment_min_samples=3)
    out = ImprovementAgent().run(ctx).output
    exp = db.query(Experiment).filter_by(variable="animation_style").one()
    assert exp.status == "concluded" and exp.result["winner"] == "motion_graphics_2d"
    assert "motion_graphics_2d kept viewers longest" in exp.conclusion
    assert out["applied"] == []                                  # auto-apply is off by default
    assert settings_service.get_all(db)["animation_style"] == "auto"
    assert db.query(Experiment).filter_by(variable="hook_length").one().status == "running"


def test_apply_endpoint(client, db):
    exp = Experiment(name="Animation style", hypothesis="h", variable="animation_style", variants=list(learning.STYLES),
                     status="concluded", result={"winner": "cinematic"})
    open_exp = Experiment(name="Hook", hypothesis="h", variable="hook_length", variants=["a", "b"], status="running")
    db.add_all([exp, open_exp])
    db.commit()
    assert client.post(f"/api/experiments/{open_exp.id}/apply").status_code == 409
    assert client.post(f"/api/experiments/{exp.id}/apply").json() == {"applied": {"animation_style": "cinematic"}}
    assert client.get("/api/settings").json()["values"]["animation_style"] == "cinematic"
    listed = client.get("/api/experiments").json()
    assert listed["experiments"][0]["assignable"] in (True, False) and listed["min_samples"] == 6


def test_category_bonus_is_bounded(db):
    idea = make_idea(db)
    for p in (95, 96, 94):
        add_result(db, idea, "cinematic", p)
    db.commit()
    bonus = learning.category_bonus(db, 3)
    assert all(-5 <= b <= 5 for b in bonus.values())
    assert learning.category_bonus(db, 10) == {}                  # not enough data: no adjustment


# --------------------------------------------------------------------------- #
# Adaptive scheduler
# --------------------------------------------------------------------------- #
def test_production_target_adapts(db):
    now = engine.utcnow()
    assert scheduler.production_target(db, 4, now) == 4
    for st in ("failed", "failed", "failed", "succeeded"):
        db.add(PipelineRun(kind="production", status=st, trigger="test"))
    db.flush()
    assert scheduler.production_target(db, 4, now) == 2
    idea = make_idea(db)
    for _ in range(8):
        db.add(Video(video_idea_id=idea.id, status="awaiting_approval"))
    db.flush()
    assert scheduler.production_target(db, 4, now) == 0          # backlog: wait for reviews


def test_scheduler_starts_daily_analytics_once(db, tmp_path):
    settings_service.update(db, {"autopilot_enabled": True, "daily_video_target": 0}, "test")
    db.commit()
    assert not any(db.get(PipelineRun, i).kind == "analytics" for i in scheduler.tick(db))
    uploaded(db, tmp_path, days_ago=3)
    first = [db.get(PipelineRun, i).kind for i in scheduler.tick(db)]
    assert first.count("analytics") == 1
    again = [db.get(PipelineRun, i).kind for i in scheduler.tick(db)]
    assert "analytics" not in again


# --------------------------------------------------------------------------- #
# Learning hooks, titles, length and topics from analytics
# --------------------------------------------------------------------------- #
def add_full(db, idea, hook, title, pct, views, dur=60, watched=40.0):
    from app.models import Script
    s = Script(video_idea_id=idea.id, hook=hook, body="b", payoff="p", voiceover_text="x", word_count=3)
    db.add(s)
    db.flush()
    v = Video(video_idea_id=idea.id, script_id=s.id, chosen_title=title, duration_s=dur, animation_style="cinematic")
    db.add(v)
    db.flush()
    db.add(VideoAnalytics(video_id=v.id, snapshot="7d", day=date.today(), views=views, avg_pct_viewed=pct, avg_view_duration_s=watched))
    return v


def test_learned_gives_no_advice_with_little_data(db):
    from app import learned
    idea = make_idea(db)
    add_full(db, idea, "Why do cats purr?", "Why cats purr", 90, 500)
    db.commit()
    out = learned.compute(db)
    assert out["best_hook_style"] is None and "winners" not in out and "duration_suggestion_s" not in out
    assert learned.topic_bonus("anything", out) == 0


def test_learned_hooks_topics_and_titles(db):
    from app import learned
    idea = make_idea(db)
    for i in range(4):
        add_full(db, idea, "Why do octopuses dream?", f"Why octopuses dream {i}?", 85 + i, 900 + i, watched=50)
    for i in range(4):
        add_full(db, idea, "The tax code is old.", f"Tax code history {i}", 55 + i, 100 + i, watched=50)
    db.commit()
    out = learned.compute(db)
    assert out["best_hook_style"] == "question"
    assert learned.hook_bonus("Why is the sky blue?", out) > learned.hook_bonus("The sky is blue.", out)
    assert learned.title_bonus("Why moons orbit?", out) > learned.title_bonus("Moon orbit facts", out)
    assert len(out["winners"]) == len(out["losers"]) == 2


def test_length_only_shortens_in_steps_and_respects_floor():
    from app import learned
    s = {"video_duration_seconds": 60, "auto_tune_length": True, "learned_preferences": {}}
    assert learned.effective_duration(s) == 60
    assert learned.next_duration(s, 35) == 50                    # one 10s step at a time
    s["learned_preferences"] = {"duration_s": 40}
    assert learned.effective_duration(s) == 40
    assert learned.next_duration(s, 30) == 30
    assert learned.next_duration(s, 45) is None                   # never lengthens
    s["video_duration_seconds"] = 35                              # operator lowered it: learned can't exceed
    assert learned.effective_duration(s) == 35
    s["auto_tune_length"] = False
    assert learned.effective_duration({**s, "video_duration_seconds": 60}) == 60


def test_improvement_stores_learned_block(db):
    idea = make_idea(db)
    for i in range(7):
        add_full(db, idea, "Why do cats purr?", f"t{i}", 80 + i, 100 * (i + 1), dur=60, watched=20.0)
    db.commit()
    ctx, _ = ctx_for(db, "analytics", "improvement", experiment_min_samples=3, video_duration_seconds=60)
    out = ImprovementAgent().run(ctx).output
    assert out["learned"]["duration_s"] == 50                      # viewers watch ~20s of 60s: step down 10s
