"""Dashboard, analytics and marketing read models.

All numbers come from the database. When there is no data (e.g. YouTube
Analytics not connected) the response says so instead of inventing figures.
"""
from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app import learning, settings_service
from app.api.deps import ACTOR, DB
from app.api.serializers import row
from app.config import get_settings
from app.integrations import INTEGRATIONS, status as integ_status
from app.models import (
    Experiment, PipelineRun, PublishingRecord, SocialPromotion, TrendingTopic, Video,
    VideoAnalytics, VideoIdea,
)

router = APIRouter(tags=["insights"])


def _integration_ready(key: str) -> bool:
    i = next(i for i in INTEGRATIONS if i.key == key)
    return integ_status(i, get_settings())["status"] == "ready"


RANK = {"24h": 1, "48h": 2, "7d": 3}


def _latest(db) -> list[VideoAnalytics]:
    """The most complete milestone (7d > 48h > 24h) per video. Daily rows cover one day each, so they are not totals."""
    best: dict[int, VideoAnalytics] = {}
    for a in db.scalars(select(VideoAnalytics).where(VideoAnalytics.snapshot.in_(tuple(RANK)))):
        if a.video_id not in best or RANK[a.snapshot] > RANK[best[a.video_id].snapshot]:
            best[a.video_id] = a
    return list(best.values())


@router.get("/dashboard")
def dashboard(db: DB):
    count = lambda q: db.scalar(q) or 0  # noqa: E731
    latest = _latest(db)
    has_analytics = bool(latest)
    active_runs = db.scalars(select(PipelineRun).where(PipelineRun.status.in_(
        ("queued", "running", "blocked", "awaiting_approval"))).order_by(PipelineRun.id.desc()).limit(10)).all()
    return {
        "videos_generated": count(select(func.count()).select_from(Video).where(
            Video.status.not_in(("draft", "rendering", "failed")))),
        "videos_published": count(select(func.count()).select_from(PublishingRecord).where(
            PublishingRecord.status == "uploaded", PublishingRecord.platform == "youtube")),
        "awaiting_approval": count(select(func.count()).select_from(Video).where(Video.status == "awaiting_approval")),
        "ideas_proposed": count(select(func.count()).select_from(VideoIdea).where(VideoIdea.status == "proposed")),
        "analytics_connected": _integration_ready("youtube_analytics"),
        "has_analytics": has_analytics,
        "total_views": sum(a.views for a in latest) if has_analytics else None,
        "subscribers_gained": sum(a.subscribers_gained for a in latest) if has_analytics else None,
        "avg_pct_viewed": (sum(a.avg_pct_viewed for a in latest if a.avg_pct_viewed is not None) /
                           max(1, sum(1 for a in latest if a.avg_pct_viewed is not None))) if has_analytics else None,
        "active_runs": [{"id": r.id, "kind": r.kind, "status": r.status, "stage": r.current_stage,
                         "error": r.error, "created_at": r.created_at.isoformat()} for r in active_runs],
        "latest_topics": [row(t, "raw") for t in db.scalars(
            select(TrendingTopic).order_by(TrendingTopic.discovered_at.desc()).limit(6))],
    }


@router.get("/analytics")
def analytics(db: DB):
    rows = db.scalars(select(VideoAnalytics).order_by(VideoAnalytics.captured_at)).all()
    connected = _integration_ready("youtube_analytics")
    if not rows:
        return {"connected": connected, "has_data": False, "timeseries": [], "top_videos": [],
                "by_topic": [], "by_style": [], "by_voice": []}

    # 24h/48h/7d snapshots are cumulative per video, so they cannot be summed
    # into a time series. Charts over time use per-day rows (snapshot="daily"),
    # which the Analytics agent stores from the API's `day` dimension.
    by_day: dict[str, dict] = {}
    for a in (r for r in rows if r.snapshot == "daily"):
        d = (a.day or a.captured_at.date()).isoformat()
        b = by_day.setdefault(d, {"date": d, "views": 0, "subscribers": 0, "likes": 0, "comments": 0, "shares": 0})
        b["views"] += a.views
        b["subscribers"] += a.subscribers_gained
        b["likes"] += a.likes
        b["comments"] += a.comments
        b["shares"] += a.shares

    latest = _latest(db)
    videos = {v.id: v for v in db.scalars(select(Video).where(Video.id.in_([a.video_id for a in latest])))}

    def group(keyfn):
        agg: dict[str, list] = {}
        for a in latest:
            k = keyfn(videos[a.video_id]) or "unknown"
            agg.setdefault(k, []).append(a)
        return [{"key": k, "videos": len(v), "avg_views": sum(x.views for x in v) / len(v),
                 "avg_pct_viewed": (sum(x.avg_pct_viewed or 0 for x in v) / len(v))} for k, v in agg.items()]

    top = sorted(latest, key=lambda a: a.views, reverse=True)[:10]
    return {
        "connected": connected, "has_data": True,
        "timeseries": sorted(by_day.values(), key=lambda b: b["date"]),
        "top_videos": [{"video_id": a.video_id, "title": videos[a.video_id].chosen_title or videos[a.video_id].idea.title,
                        "views": a.views, "avg_pct_viewed": a.avg_pct_viewed, "snapshot": a.snapshot,
                        "retention_curve": a.retention_curve or [], "traffic_sources": a.traffic_sources or {}}
                       for a in top],
        "by_topic": group(lambda v: v.idea.topic.category),
        "by_style": group(lambda v: v.animation_style),
        "by_voice": group(lambda v: v.voice_personality),
    }


@router.get("/marketing")
def marketing(db: DB):
    promos = db.scalars(select(SocialPromotion).order_by(SocialPromotion.id.desc()).limit(200)).all()
    vids = {v.id: v for v in db.scalars(select(Video).where(Video.id.in_({p.video_id for p in promos})))} if promos else {}
    return {
        "promotions": [{**row(p), "video_title": (vids[p.video_id].chosen_title or vids[p.video_id].idea.title)
                        if p.video_id in vids else None} for p in promos],
        "communities": sorted({p.community for p in promos if p.community}),
        "referrals": [{"platform": p.platform, "clicks": p.referral_clicks} for p in promos if p.referral_clicks is not None],
    }


@router.get("/experiments")
def experiments(db: DB):
    s = settings_service.get_all(db)
    return {
        "experiments": [{**row(e), "assignable": e.variable in learning.ASSIGNABLE}
                        for e in db.scalars(select(Experiment).order_by(Experiment.id.desc()))],
        "min_samples": s["experiment_min_samples"],
        "auto_apply": s["auto_apply_learnings"],
        "category_bonus": (s.get("learned_preferences") or {}).get("category_bonus") or {},
    }


@router.post("/experiments/{exp_id}/apply")
def apply_experiment(exp_id: int, db: DB):
    exp = db.get(Experiment, exp_id)
    if exp is None:
        raise HTTPException(404, "Experiment not found")
    try:
        change = learning.apply_winner(db, exp, ACTOR)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return {"applied": change}
