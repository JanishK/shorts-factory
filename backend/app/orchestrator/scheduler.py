"""Autopilot: starts pipelines on a schedule when enabled in Settings.

Off by default. It never stacks runs: a new discovery run is created only when
no discovery run is queued, running or blocked, and production runs are capped
by the daily video target.

To save compute, the production target adapts (it never goes above the
setting): it is halved when more than half of the recent production runs
failed, and production pauses while finished videos are piling up unreviewed
(a backlog of twice the daily target). Analytics runs once a day when a
YouTube channel is connected.
"""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import settings_service
from app.models import PipelineRun, PublishingRecord, Video, VideoIdea
from app.orchestrator.engine import create_run, utcnow

ACTIVE = ("queued", "running", "blocked", "awaiting_approval")


def tick(db: Session) -> list[int]:
    s = settings_service.get_all(db)
    if not s["autopilot_enabled"]:
        return []
    created: list[int] = []
    now = utcnow()

    # Discovery every N hours
    active_discovery = db.scalar(select(func.count()).select_from(PipelineRun)
                                 .where(PipelineRun.kind == "discovery", PipelineRun.status.in_(ACTIVE)))
    last = db.scalar(select(func.max(PipelineRun.created_at)).where(PipelineRun.kind == "discovery"))
    if not active_discovery and (last is None or now - last >= timedelta(hours=s["trend_discovery_interval_hours"])):
        created.append(create_run(db, "discovery", trigger="schedule").id)

    # Production up to the daily target, from approved ideas, best score first
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    started_today = db.scalar(select(func.count()).select_from(PipelineRun)
                              .where(PipelineRun.kind == "production", PipelineRun.created_at >= day_start))
    remaining = production_target(db, s["daily_video_target"], now) - (started_today or 0)
    if remaining > 0:
        ideas = db.scalars(select(VideoIdea).where(VideoIdea.status == "approved")
                           .order_by(VideoIdea.score_total.desc().nullslast()).limit(remaining)).all()
        for idea in ideas:
            idea.status = "in_production"
            created.append(create_run(db, "production", trigger="schedule", video_idea_id=idea.id).id)

    # Analytics once a day, only when there is something to measure.
    uploaded = db.scalar(select(func.count()).select_from(PublishingRecord).where(PublishingRecord.status == "uploaded", PublishingRecord.platform == "youtube"))
    last_a = db.scalar(select(func.max(PipelineRun.created_at)).where(PipelineRun.kind == "analytics"))
    active_a = db.scalar(select(func.count()).select_from(PipelineRun)
                         .where(PipelineRun.kind == "analytics", PipelineRun.status.in_(ACTIVE)))
    if uploaded and not active_a and (last_a is None or now - last_a >= timedelta(hours=24)):
        created.append(create_run(db, "analytics", trigger="schedule").id)

    db.commit()
    return created


def production_target(db: Session, target: int, now) -> int:
    """Today's production cap: the setting, reduced when work would be wasted."""
    backlog = db.scalar(select(func.count()).select_from(Video).where(Video.status.in_(("awaiting_approval", "approved"))))
    if target and (backlog or 0) >= 2 * target:
        return 0
    recent = db.scalars(select(PipelineRun.status).where(
        PipelineRun.kind == "production", PipelineRun.status.in_(("succeeded", "failed")),
        PipelineRun.created_at >= now - timedelta(hours=48))).all()
    if len(recent) >= 4 and sum(st == "failed" for st in recent) / len(recent) > 0.5:
        return target // 2
    return target
